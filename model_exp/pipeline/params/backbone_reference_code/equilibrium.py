"""Static assignment on a directed multigraph; distances and demand must be positive."""
import numpy as np
from scipy.optimize import brentq
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


class Routes:
    def __init__(self, n, tails, heads, origins, destinations, quantity):
        self.n = n
        self.u, self.v = np.asarray(tails), np.asarray(heads)
        self.key = self.u.astype(np.int64) * n + self.v
        self.keys, self.groups = np.unique(self.key, return_inverse=True)
        self.source, self.oi = np.unique(origins, return_inverse=True)
        self.dst, self.q = np.asarray(destinations), np.asarray(quantity, dtype=float)

    def shortest(self, cost):
        if not np.all(np.isfinite(cost) & (cost > 0)):
            raise ValueError("link costs must be finite and positive")
        # CSR construction adds parallel edge weights. Explicitly select one
        # cheapest link per ordered node pair, breaking ties by input link ID order.
        group_min = np.full(len(self.keys), np.inf)
        np.minimum.at(group_min, self.groups, cost)
        eligible = np.flatnonzero(cost == group_min[self.groups])
        winner = np.full(len(self.keys), len(cost))
        np.minimum.at(winner, self.groups[eligible], eligible)
        graph = csr_matrix((group_min, (self.u[winner], self.v[winner])), shape=(self.n, self.n))
        distance, prev = dijkstra(graph, directed=True, indices=self.source, return_predecessors=True)
        return distance[self.oi, self.dst], prev, winner

    def walk(self, prev, winner):
        ids = np.arange(len(self.dst))
        current = self.dst.copy()
        for _ in range(self.n):
            moving = current != self.source[self.oi[ids]]
            ids, current = ids[moving], current[moving]
            if not len(ids):
                return
            parent = prev[self.oi[ids], current]
            if np.any(parent < 0):
                raise ValueError("unreachable demand in assignment")
            edge = winner[np.searchsorted(self.keys, parent.astype(np.int64) * self.n + current)]
            yield ids, edge
            current = parent
        raise ValueError("predecessor cycle")

    def assign(self, cost):
        dist, prev, winner = self.shortest(cost)
        if not np.isfinite(dist).all():
            raise ValueError("unreachable demand must be classified first")
        load = np.zeros(len(cost))
        for ids, edge in self.walk(prev, winner):
            np.add.at(load, edge, self.q[ids])
        if not np.isclose(load @ cost, self.q @ dist, rtol=1e-10):
            raise ArithmeticError("path cost mismatch")
        return load


def solve(routes, free, cap, target=.003, iterations=240, alpha=.15, beta=4.):
    """Frank-Wolfe with feasible corrective exchanges among past AON assignments."""
    if not (0 < alpha <= 1 and 1 <= beta <= 10): raise ValueError('Invalid BPR parameters')

    def ratio(x):
        if np.min(x) < -1e-7: raise ArithmeticError('Meaningfully negative link flow in BPR evaluation')
        return np.maximum(x,0.) / cap

    def travel(x):
        return free * (1 + alpha * ratio(x)**beta)

    def objective(x):
        return (free*x) @ (1 + (alpha/(beta+1))*ratio(x)**beta)

    def step(x, direction, limit):
        def derivative(s):
            return direction @ travel(x + s*direction)
        if derivative(0) >= 0:
            return 0.
        if derivative(limit) <= 0:
            return limit
        return brentq(derivative, 0, limit, xtol=1e-13)

    x = routes.assign(free)
    columns, costs, weights = [x.copy()], [free.copy()], np.ones(1)
    log = []
    for i in range(iterations+1):
        t = travel(x)
        y = routes.assign(t)
        total = x @ t
        best = y @ t
        gap = (total-best)/total
        log.append(dict(iteration=i, relative_gap=float(gap), beckmann=float(objective(x)),
                        total_vehicle_seconds=float(total), shortest_vehicle_seconds=float(best)))
        if gap <= target or i == iterations:
            break
        size = step(x, y-x, 1.)
        x = x + size*(y-x)
        weights = np.r_[weights*(1-size), size]
        columns.append(y)
        costs.append(t)
        # Away transfers preserve feasible path mixtures and conserve each OD.
        if (i+1) % 6 == 0:
            matrix = np.array(columns)
            for _ in range(150):
                gradients = matrix @ travel(x)
                receiver = int(np.argmin(gradients))
                giver = int(np.argmax(np.where(weights > 1e-13, gradients, -np.inf)))
                if gradients[giver] - gradients[receiver] <= total * .00015:
                    break
                direction = matrix[receiver] - matrix[giver]
                size = step(x, direction, weights[giver])
                if size <= 1e-14:
                    break
                x += size*direction
                weights[giver] -= size
                weights[receiver] += size
    if any(b["beckmann"] > a["beckmann"]*(1+1e-10) for a,b in zip(log,log[1:])):
        raise ArithmeticError("objective increased")
    if not np.isclose(weights.sum(), 1) or not np.allclose(weights @ np.asarray(columns), x,
                                                            rtol=1e-9, atol=1e-7):
        raise ArithmeticError("mixture did not reconstruct assigned link flow")
    return x, travel(x), log, weights, costs
