"""Export fitted coefficients and feature scalings for the locked Log-Poisson GLM (lam=5, blend=0.35)."""
import csv, json
from collections import defaultdict
import numpy as np
from scipy.optimize import minimize
from fit_demand import BASE_FEATURES, HERE, build_features, read

RICH_FEATURE_NAMES = list(BASE_FEATURES) + [
    "res_share", "log1p_emp_per_pop", "workers_per_hh", "log1p_tot_area", "is_core", "landuse_mix_idx"
]

def main():
    lock = json.loads((HERE / "model_lock.json").read_bytes())
    cfg = lock["selected_positive"]
    assert cfg["model"] == "LogPoisson_GLM_5", f"Unexpected locked model: {cfg}"
    lam = 5.0
    frows = [r for r in read("features.csv") if r["active_flag"] not in ("gateway", "external")]
    idx = {r["zone_id"]: i for i, r in enumerate(frows)}
    _, x_rich = build_features(frows)
    folds = defaultdict(lambda: np.zeros(len(frows), dtype=float))
    for r in read("folds.csv"):
        folds[r["purpose"], r["side"]][idx[r["zone_id"]]] += float(r["trips"])
    out = []
    for (purpose, side), y in sorted(folds.items()):
        use = y > 0
        xx = x_rich[use]
        mu = xx.mean(axis=0)
        sd = xx.std(axis=0)
        scales = np.where(sd > 1e-9, sd, 1.0)
        xs = (xx - mu) / scales
        yv = y[use]
        ys = yv / max(yv.mean(), 1e-9)
        xb = np.column_stack([np.ones(len(xs)), xs])
        def obj_grad(w):
            eta = np.clip(xb @ w, -15.0, 15.0)
            m = np.exp(eta)
            loss = float(np.sum(m - ys * eta) + 0.5 * lam * np.sum(w[1:] ** 2))
            g = xb.T @ (m - ys)
            g[1:] += lam * w[1:]
            return loss, g
        res = minimize(obj_grad, np.zeros(xb.shape[1]), jac=True, method="L-BFGS-B")
        w_hat = res.x
        for fname, m_val, s_val, b_val in zip(RICH_FEATURE_NAMES, mu, scales, w_hat[1:]):
            out.append(dict(
                model=cfg["model"],
                lam=lam,
                blend=cfg["blend"],
                purpose=purpose,
                side=side,
                applied=purpose != "home_work",
                feature=fname,
                feature_mean=format(float(m_val), ".12g"),
                feature_scale=format(float(s_val), ".12g"),
                beta=format(float(b_val), ".12g"),
                log_intercept=format(float(w_hat[0]), ".12g"),
                trained_positive_cells=int(use.sum()),
            ))
    with (HERE / "coefficients.csv").open("w", encoding="utf8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n")
        wr.writeheader()
        wr.writerows(out)

if __name__ == "__main__":
    main()
