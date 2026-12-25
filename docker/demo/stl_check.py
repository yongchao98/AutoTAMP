"""Independent check of a planned trajectory against an STL formula.

It shares no code with the MILP: the trajectory is a linear interpolation of timed
way-points, sampled every millisecond plus at every way-point, and the formula is
evaluated on the finite trace (nothing is known after the last way-point).

Formulas are nested tuples:
  ("in", box)  ("out", box, margin)  ("and", f, g, ...)  ("or", f, g, ...)
  ("F", a, b, f)  ("G", a, b, f)  ("U", a, b, f, g)
box = (xmin, xmax, ymin, ymax)
"""
import numpy as np

TOL = 1e-5


def sample(plan, step=1e-3):
    """plan: [[x, y, t], ...] -> (times, points)"""
    p = np.asarray(plan, dtype=float)
    n = int(np.ceil((p[-1, 2] - p[0, 2]) / step)) + 1
    t = np.union1d(np.linspace(p[0, 2], p[-1, 2], n), p[:, 2])
    return t, np.stack([np.interp(t, p[:, 2], p[:, k]) for k in (0, 1)], axis=1)


def inside(points, box, grow=0.0):
    x, y = points[:, 0], points[:, 1]
    return ((x > box[0] - grow) & (x < box[1] + grow)
            & (y > box[2] - grow) & (y < box[3] + grow))


def _window(t, a, b):
    lo = np.searchsorted(t, t + a - 1e-9, side="left")
    hi = np.searchsorted(t, t + b + 1e-9, side="right")
    return lo, np.maximum(hi, lo)


def _any_between(signal, lo, hi):
    c = np.concatenate([[0], np.cumsum(signal)])
    return c[hi] - c[lo] > 0


def evaluate(f, t, pts):
    op = f[0]
    if op == "in":
        return inside(pts, f[1], TOL)
    if op == "out":
        return ~inside(pts, f[1], f[2] - TOL)
    if op == "and":
        return np.logical_and.reduce([evaluate(g, t, pts) for g in f[1:]])
    if op == "or":
        return np.logical_or.reduce([evaluate(g, t, pts) for g in f[1:]])
    lo, hi = _window(t, f[1], f[2])
    if op == "F":
        return _any_between(evaluate(f[3], t, pts), lo, hi)
    if op == "G":
        return ~_any_between(~evaluate(f[3], t, pts), lo, hi)
    if op == "U":
        hold, reach = evaluate(f[3], t, pts), evaluate(f[4], t, pts)
        # index of the first sample at or after i where "hold" is false
        first_bad = np.full(len(t) + 1, len(t) - 1)
        for i in range(len(t) - 1, -1, -1):
            first_bad[i] = first_bad[i + 1] if hold[i] else i
        hi = np.maximum(np.minimum(hi, first_bad[:-1] + 1), lo)
        return _any_between(reach, lo, hi)
    raise ValueError("unknown operator " + op)


def satisfied(f, plan):
    t, pts = sample(plan)
    return bool(evaluate(f, t, pts)[0])


def max_l1_speed(plan):
    p = np.asarray(plan, dtype=float)
    d = np.abs(np.diff(p[:, :2], axis=0)).sum(axis=1)
    return float((d / np.diff(p[:, 2])).max())


def min_distance(plan_a, plan_b):
    """Smallest centre distance (Chebyshev, Euclidean); a finished robot stays put."""
    end = max(plan_a[-1][2], plan_b[-1][2])
    a, b = (np.asarray(p, dtype=float) for p in (plan_a, plan_b))
    t = np.union1d(np.arange(0, end, 1e-3), np.concatenate([a[:, 2], b[:, 2]]))
    d = np.stack([np.interp(t, a[:, 2], a[:, k]) - np.interp(t, b[:, 2], b[:, k])
                  for k in (0, 1)], axis=1)
    both = t <= min(a[-1, 2], b[-1, 2])
    return (float(np.abs(d).max(axis=1).min()), float(np.hypot(*d.T).min()),
            float(np.abs(d[both]).max(axis=1).min()))


def from_node(node, margin):
    """Formula tuple of the Node tree that is handed to PWLPlan.plan()."""
    if node.op in ("mu", "negmu"):
        b = [float(v) for v in node.info["b"]]
        box = (-b[0], b[1], -b[2], b[3])
        return ("in", box) if node.op == "mu" else ("out", box, margin)
    deps = [from_node(d, margin) for d in node.deps]
    if node.op in ("and", "or"):
        return (node.op, *deps)
    return ({"A": "G"}.get(node.op, node.op), *node.info["int"], *deps)
