"""Fit the preregistered spatial household-survey demand model via 5-fold RHTS CV.
Compares Ridge, KernelRidge (RBF), Pure-NumPy CART GBDT, Log-Poisson GLM, and their Stacked Ensemble
strictly on upstream 2010/11 RHTS folds.csv and features.csv. No validation data paths.
"""
import csv
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"
import numpy as np
from scipy.optimize import minimize

HERE = Path(__file__).resolve().parent
BASE_FEATURES = ("population", "households", "workers", "employment_total", "resarea", "nonresarea")


def read(name):
    with (HERE / name).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def build_features(frows):
    raw = np.array([[float(r[k]) for k in BASE_FEATURES] for r in frows], dtype=float)
    x_base = np.log1p(raw)
    pop, hh, wrk, emp, res, nonres = [raw[:, i] for i in range(6)]
    tot_area = res + nonres
    res_share = res / np.maximum(tot_area, 1.0)
    jobs_per_pop = np.log1p(emp / np.maximum(pop, 1.0))
    wrk_per_hh = wrk / np.maximum(hh, 1.0)
    log_area = np.log1p(tot_area)
    is_core = np.array([1.0 if r["active_flag"] == "core" else 0.0 for r in frows], dtype=float)
    mix_idx = 4.0 * res_share * (1.0 - res_share)
    x_rich = np.column_stack([x_base, res_share, jobs_per_pop, wrk_per_hh, log_area, is_core, mix_idx])
    return x_base, x_rich


def standardize(x):
    mu = x.mean(axis=0)
    sd = x.std(axis=0)
    return (x - mu) / np.where(sd > 1e-9, sd, 1.0)


def pred_ridge(x, y, lam):
    valid = y > 0
    xs = standardize(x[valid])
    raw = np.sqrt(y[valid])
    ym = raw.mean()
    w = np.linalg.solve(xs.T @ xs + lam * np.eye(xs.shape[1]), xs.T @ (raw - ym))
    est = np.maximum(0.0, ym + xs @ w) ** 2
    out = np.zeros_like(y)
    out[valid] = est * (y[valid].sum() / max(est.sum(), 1e-12))
    return out


def pred_krr(x, y, lam=1.0, gamma=0.03):
    valid = y > 0
    xs = standardize(x[valid])
    raw = np.sqrt(y[valid])
    ym = raw.mean()
    sq = np.sum((xs[:, None, :] - xs[None, :, :]) ** 2, axis=2)
    kmat = np.exp(-gamma * sq)
    alpha = np.linalg.solve(kmat + lam * np.eye(len(xs)), raw - ym)
    est = np.maximum(0.0, ym + kmat @ alpha) ** 2
    out = np.zeros_like(y)
    out[valid] = est * (y[valid].sum() / max(est.sum(), 1e-12))
    return out


def _fit_tree(xs, res, l2=10.0, max_depth=2, min_leaf=5):
    n, d = xs.shape
    def build(indices, depth):
        val = float(res[indices].sum() / (len(indices) + l2))
        if depth == 0 or len(indices) < 2 * min_leaf:
            return ("leaf", val)
        best_gain = 1e-9
        best_split = None
        parent = (res[indices].sum() ** 2) / (len(indices) + l2)
        for j in range(d):
            col = xs[indices, j]
            order = np.argsort(col, kind="mergesort")
            scol = col[order]
            sres = res[indices[order]]
            csum = np.cumsum(sres)
            tot = csum[-1]
            for k in range(min_leaf, len(indices) - min_leaf + 1):
                if scol[k] == scol[k - 1]:
                    continue
                ls = csum[k - 1]
                rs = tot - ls
                gain = (ls * ls) / (k + l2) + (rs * rs) / (len(indices) - k + l2) - parent
                if gain > best_gain:
                    best_gain = gain
                    best_split = (j, 0.5 * (scol[k - 1] + scol[k]))
        if best_split is None:
            return ("leaf", val)
        j, thr = best_split
        mask = xs[indices, j] <= thr
        return ("node", j, thr, build(indices[mask], depth - 1), build(indices[~mask], depth - 1))
    tree = build(np.arange(n), max_depth)
    def eval_row(row):
        node = tree
        while node[0] != "leaf":
            node = node[3] if row[node[1]] <= node[2] else node[4]
        return node[1]
    return np.array([eval_row(xs[i]) for i in range(n)], dtype=float)


def pred_gbdt(x, y, n_trees=25, lr=0.12, l2=10.0, max_depth=2):
    valid = y > 0
    xs = standardize(x[valid])
    raw = np.sqrt(y[valid])
    pred = np.full(len(raw), raw.mean(), dtype=float)
    for _ in range(n_trees):
        pred += lr * _fit_tree(xs, raw - pred, l2=l2, max_depth=max_depth, min_leaf=5)
    est = np.maximum(0.0, pred) ** 2
    out = np.zeros_like(y)
    out[valid] = est * (y[valid].sum() / max(est.sum(), 1e-12))
    return out


def pred_poisson(x, y, lam=5.0):
    valid = y > 0
    xs = standardize(x[valid])
    yv = y[valid]
    ys = yv / max(yv.mean(), 1e-9)
    xb = np.column_stack([np.ones(len(xs)), xs])
    def obj_grad(w):
        eta = np.clip(xb @ w, -15.0, 15.0)
        mu = np.exp(eta)
        loss = float(np.sum(mu - ys * eta) + 0.5 * lam * np.sum(w[1:] ** 2))
        g = xb.T @ (mu - ys)
        g[1:] += lam * w[1:]
        return loss, g
    res = minimize(obj_grad, np.zeros(xb.shape[1]), jac=True, method="L-BFGS-B")
    est = np.exp(np.clip(xb @ res.x, -15.0, 15.0))
    out = np.zeros_like(y)
    out[valid] = est * (yv.sum() / max(est.sum(), 1e-12))
    return out


def blend_factors(y, est, blend):
    valid = y > 0
    factors = np.ones_like(y)
    factors[valid] = (1.0 - blend) + blend * np.clip(est[valid] / y[valid], 0.35, 2.8)
    return factors


def main():
    frows = [r for r in read("features.csv") if r["active_flag"] not in ("gateway", "external")]
    zone = [r["zone_id"] for r in frows]
    idx = {z: i for i, z in enumerate(zone)}
    x_base, x_rich = build_features(frows)
    data = defaultdict(lambda: np.zeros((5, len(zone)), dtype=float))
    for r in read("folds.csv"):
        data[r["purpose"], r["side"]][int(r["fold"]), idx[r["zone_id"]]] = float(r["trips"])

    candidates = {
        "Ridge_Base_10": lambda y: pred_ridge(x_base, y, 10.0),
        "KernelRidge_RBF": lambda y: pred_krr(x_rich, y, 1.0, 0.03),
        "CART_GBDT_d2": lambda y: pred_gbdt(x_rich, y, 25, 0.12, 10.0, 2),
        "LogPoisson_GLM_5": lambda y: pred_poisson(x_rich, y, 5.0),
        "Stack_KRR_GBDT_Pois": lambda y: (
            0.35 * pred_krr(x_rich, y, 1.0, 0.03)
            + 0.35 * pred_gbdt(x_rich, y, 25, 0.12, 10.0, 2)
            + 0.30 * pred_poisson(x_rich, y, 5.0)
        ),
    }

    cache = {}
    for mname, fn in candidates.items():
        for key, ftab in sorted(data.items()):
            for fold in range(5):
                tr = ftab[np.arange(5) != fold].sum(axis=0)
                cache[(mname, key, fold)] = fn(tr)

    scores = []
    # Direct baseline (blend = 0)
    direct_d = []
    for key, ftab in sorted(data.items()):
        for fold in range(5):
            tr = ftab[np.arange(5) != fold].sum(axis=0)
            te = ftab[fold]
            direct_d.append(float(np.abs(te / te.sum() - tr / tr.sum()).sum()))
    scores.append(dict(model="Direct_ZeroBlend", blend=0.0, mean_fold_share_l1=float(np.mean(direct_d))))

    for mname in candidates:
        for blend in (0.15, 0.25, 0.35, 0.50):
            dists = []
            for key, ftab in sorted(data.items()):
                for fold in range(5):
                    tr = ftab[np.arange(5) != fold].sum(axis=0)
                    te = ftab[fold]
                    fac = blend_factors(tr, cache[(mname, key, fold)], blend)
                    pred = tr * fac
                    dists.append(float(np.abs(te / te.sum() - pred / pred.sum()).sum()))
            scores.append(dict(model=mname, blend=blend, mean_fold_share_l1=float(np.mean(dists))))

    with (HERE / "cv.csv").open("w", encoding="utf8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["model", "blend", "mean_fold_share_l1"], lineterminator="\n")
        wr.writeheader()
        wr.writerows(scores)

    best = min((r for r in scores if r["blend"] > 0), key=lambda c: (c["mean_fold_share_l1"], c["blend"], c["model"]))
    base = scores[0]
    win_fn = candidates[best["model"]]

    path = HERE / "ml_factors.csv"
    with path.open("w", encoding="utf8", newline="") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["purpose", "side", "zone_id", "factor"])
        for (purpose, side), ftab in sorted(data.items()):
            y_all = ftab.sum(axis=0)
            fac = blend_factors(y_all, win_fn(y_all), best["blend"])
            wr.writerows((purpose, side, z, format(v, ".15g")) for z, v in zip(zone, fac))

    report = {
        "seed": 20261129,
        "criterion": "mean L1 distance of independently normalised withheld shares; equal weight folds, purposes, and sides",
        "direct": base,
        "selected_positive": best,
        "cv_improved": best["mean_fold_share_l1"] < base["mean_fold_share_l1"],
        "n_s2_cells_excluding_all_named_gateways": len(zone),
        "cv_splits": 5,
        "models_compared": list(candidates.keys()),
        "frozen_inputs_and_outputs": {
            n: hashlib.sha256((HERE / n).read_bytes()).hexdigest()
            for n in ("protocol.md", "prepare_training.py", "fit_demand.py", "ml_demand.py", "folds.csv", "features.csv", "cv.csv", "ml_factors.csv", "training_inputs.json")
        },
    }
    (HERE / "model_lock.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
