"""Second free solver for the same model: OR-Tools CP-SAT.

The planner writes "z = 1 implies row >= 0" as row + M (1 - z) >= 0 with M = 1000. Here
the M terms are read back and given to CP-SAT as real implications. Positions and times
live on a grid of 1e-4, every row is rounded to the safe side, and the caller checks the
answer against the original floating-point rows.
"""
import math

from ortools.sat.python import cp_model

BIG_M = 1e3
UNITS = 10000          # grid steps per unit of length or time
SCALES = (1, 2, 10, 100, 1000, 10000)


def _scale(coefficients):
    for s in SCALES:
        if all(abs(c * s - round(c * s)) < 1e-9 for c in coefficients):
            return s
    raise ValueError("coefficient too fine for the grid: %r" % (coefficients,))


def _eliminate(model):
    """Equality rows define one variable; return {index: (terms, const)}."""
    defined = {}
    for row in model.rows:
        if not row.equality:
            continue
        terms, const = _expand(row.expr.terms, row.expr.const, defined)
        if not terms:
            if abs(const) > 1e-6:
                raise ValueError("contradicting equality rows")
            continue
        k = next(i for i, c in terms.items() if abs(abs(c) - 1) < 1e-12)
        c = terms.pop(k)
        defined[k] = ({i: -v / c for i, v in terms.items()}, -const / c)
        for j, (t, q) in list(defined.items()):
            if k in t:
                defined[j] = _expand(t, q, {k: defined[k]})
    return defined


def _expand(terms, const, defined):
    out = {}
    for i, c in terms.items():
        if i in defined:
            t, q = defined[i]
            const += c * q
            for j, v in t.items():
                out[j] = out.get(j, 0.0) + c * v
        else:
            out[i] = out.get(i, 0.0) + c
    return {i: c for i, c in out.items() if abs(c) > 1e-12}, const


def solve(model, wrong_sign, time_limit, threads, gap, verbose):
    """Return (values or None, information)."""
    if (any(v not in (0, -math.inf) for v in model.lower)
            or any(v not in (1.0, math.inf) for v in model.upper)):
        raise ValueError("this backend knows no variable bounds other than the default ones")
    cp = cp_model.CpModel()
    defined = _eliminate(model)
    reach = int(BIG_M / 10 * UNITS)
    var = []
    for i, is_binary in enumerate(model.binary):
        if is_binary:
            var.append(cp.new_bool_var(""))
        elif i in defined:
            var.append(None)
        else:
            var.append(cp.new_int_var(0 if model.lower[i] == 0 else -reach, reach, ""))

    def linear(terms, const):
        s = _scale(list(terms.values()))
        expr = sum(round(c * s) * var[i] for i, c in terms.items())
        return s, expr, const * s * UNITS

    seen = set()
    for row in model.rows:
        if row.equality:
            continue
        literals, plain, const = [], {}, row.expr.const
        for i, c in row.expr.terms.items():
            if model.binary[i] and c <= -BIG_M:
                literals.append(i)
                const += c
            elif c != 0.0:
                plain[i] = c
        key = (frozenset(literals), frozenset(plain.items()), round(const, 9))
        if key in seen:
            continue
        seen.add(key)
        if plain and all(model.binary[i] for i in plain):
            done = cp.add(sum(round(c) * var[i] for i, c in plain.items())
                          >= math.ceil(-const - 1e-6))
        else:
            terms, const = _expand(plain, const, defined)
            if terms:
                _, expr, offset = linear(terms, const)
                done = cp.add(expr >= math.ceil(-offset - 1e-3))
            elif const >= -1e-9:
                continue
            else:
                done = cp.add_bool_or([])
        if literals:
            done.only_enforce_if([var[i] for i in literals])
    for r in model.abs_rows:
        k = next(iter(r.result.terms))
        terms, const = _expand(r.arg.terms, r.arg.const, defined)
        s, expr, offset = linear(terms, const)
        # a start or goal between two grid points: |x| is rounded up, which is the safe
        # side where a larger |x| can only hurt
        if s != 1 or (k in wrong_sign and abs(offset - round(offset)) > 1e-6):
            raise ValueError("start or goal is not on the grid of 1e-4")
        plus = expr + math.ceil(offset - 1e-6)
        # written out, because add_abs_equality() of ortools 9.12 loses the sign of the
        # constant part in its second, negated expression
        minus = sum(-round(c) * var[i] for i, c in terms.items()) + math.ceil(-offset - 1e-6)
        if k in wrong_sign:
            cp.add_max_equality(var[k], [plus, minus])
        else:
            cp.add(var[k] >= plus)
            cp.add(var[k] >= minus)
    terms, const = _expand(model.objective.terms, model.objective.const, defined)
    cp.minimize(sum(round(c) * var[i] for i, c in terms.items()))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit or 2000)
    solver.parameters.num_workers = threads
    solver.parameters.relative_gap_limit = float(gap)
    solver.parameters.log_search_progress = verbose
    status = solver.solve(cp)
    found = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    info = {"solver": "CP-SAT", "status": solver.status_name(status),
            "rows": len(model.rows), "different_rows": len(seen), "cols": len(var),
            "binaries": sum(model.binary),
            "objective": solver.objective_value / UNITS if found else None,
            "bound": solver.best_objective_bound / UNITS, "seconds": solver.wall_time}
    if not found:
        return None, info
    values = [0.0 if v is None else solver.value(v) / (1 if b else UNITS)
              for v, b in zip(var, model.binary)]
    for k, (terms, const) in defined.items():
        values[k] = const + sum(c * values[i] for i, c in terms.items())
    return values, info
