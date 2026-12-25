"""Thin stand-in for the part of the gurobipy API that PWLPlan.py uses, on free solvers.

This is NOT Gurobi. It lets the unmodified planner run without a Gurobi licence.
Put its folder on PYTHONPATH only when the real gurobipy is not wanted.

abs_(x): y == |x| is modelled as y >= x, y >= -x. That is exact whenever y can only
help a constraint by being small. For every y that appears with the other sign, a
binary variable and two big-M rows force equality. The case is decided per variable.

Environment: MILP_SOLVER=highs (default) or cpsat (OR-Tools, see cpsat_backend.py),
HIGHS_TIME_LIMIT (s, replaces the limit set by the caller), HIGHS_THREADS (default 2),
HIGHS_LOG=1 (print the solver log); the last three hold for both solvers.
"""
import os
import sys

import highspy
import numpy as np

__all__ = ["Model", "GRB", "abs_", "GurobiError"]


class GurobiError(Exception):
    pass


class _Param:
    TimeLimit = "TimeLimit"
    IntFeasTol = "IntFeasTol"
    MIPGap = "MIPGap"


class GRB:
    INFINITY = float("inf")
    BINARY = "B"
    CONTINUOUS = "C"
    MINIMIZE = 1
    Param = _Param


class LinExpr:
    __slots__ = ("terms", "const")
    __array_ufunc__ = None  # numpy scalars defer to __radd__, __rmul__, ...

    def __init__(self, terms=None, const=0.0):
        self.terms = terms if terms is not None else {}
        self.const = const

    def _plus(self, other, sign):
        terms = dict(self.terms)
        if isinstance(other, LinExpr):
            for k, v in other.terms.items():
                terms[k] = terms.get(k, 0.0) + sign * v
            return LinExpr(terms, self.const + sign * other.const)
        return LinExpr(terms, self.const + sign * float(other))

    def __add__(self, other):
        return self._plus(other, 1.0)

    __radd__ = __add__

    def __sub__(self, other):
        return self._plus(other, -1.0)

    def __rsub__(self, other):
        return (self * -1.0)._plus(other, 1.0)

    def __mul__(self, c):
        c = float(c)
        return LinExpr({k: v * c for k, v in self.terms.items()}, self.const * c)

    __rmul__ = __mul__

    def __neg__(self):
        return self * -1.0

    def __ge__(self, other):
        return _Row(self - other, False)

    def __le__(self, other):
        return _Row((self - other) * -1.0, False)

    def __eq__(self, other):
        if isinstance(other, _Abs):
            return _AbsRow(self, other.arg)
        return _Row(self - other, True)

    __hash__ = None


class Var(LinExpr):
    __slots__ = ("model", "index")

    def __init__(self, model, index):
        super().__init__({index: 1.0}, 0.0)
        self.model = model
        self.index = index

    @property
    def X(self):
        if self.model.solution is None:
            raise AttributeError("no solution available")
        return self.model.solution[self.index]


class _Row:
    __slots__ = ("expr", "equality")

    def __init__(self, expr, equality):
        self.expr = expr
        self.equality = equality


class _Abs:
    def __init__(self, arg):
        self.arg = arg


class _AbsRow:
    def __init__(self, result, arg):
        self.result = result
        self.arg = arg


def abs_(var):
    return _Abs(var)


class _Params:
    TimeLimit = None
    IntFeasTol = 1e-6
    MIPGap = 1e-4


class Model:
    ABS_M = 1e3

    def __init__(self, name=""):
        self.name = name
        self.Params = _Params()
        self.lower, self.upper, self.binary = [], [], []
        self.rows, self.abs_rows = [], []
        self.objective = LinExpr()
        self.solution = None
        self.info = {}

    def addVar(self, lb=0.0, ub=GRB.INFINITY, vtype=GRB.CONTINUOUS):
        is_binary = vtype == GRB.BINARY
        self.lower.append(lb)
        self.upper.append(1.0 if is_binary else ub)
        self.binary.append(is_binary)
        return Var(self, len(self.lower) - 1)

    def addVars(self, n, lb=0.0):
        return {i: self.addVar(lb=lb) for i in range(n)}

    def addConstr(self, row):
        if isinstance(row, _AbsRow):
            self.abs_rows.append(row)
        elif isinstance(row, _Row):
            self.rows.append(row)
        else:
            raise GurobiError("not a constraint")

    def addConstrs(self, rows):
        for row in rows:
            self.addConstr(row)

    def update(self):
        """Nothing is buffered."""

    def setParam(self, name, value):
        setattr(self.Params, name, value)

    def setObjective(self, expr, sense=GRB.MINIMIZE):
        if sense != GRB.MINIMIZE:
            raise GurobiError("only minimisation is supported")
        self.objective = expr

    def getAttr(self, name):
        if name == "NumBinVars":
            return sum(self.binary)
        raise GurobiError("unsupported attribute " + name)

    def write(self, _path):
        """The planner dumps test.lp for debugging only; not needed."""

    def dispose(self):
        """Python frees the model."""

    def _abs_needing_equality(self):
        """Results of abs() that a constraint would like to be too large."""
        wrong_sign = set()
        results = {next(iter(r.result.terms)) for r in self.abs_rows}
        for row in self.rows:
            for k, v in row.expr.terms.items():
                if k in results and (row.equality or v > 0):
                    wrong_sign.add(k)
        for k, v in self.objective.terms.items():
            if k in results and v < 0:
                wrong_sign.add(k)
        return wrong_sign

    def _linearise_abs(self):
        """Return the number of abs() results that needed a binary variable."""
        wrong_sign = self._abs_needing_equality()
        for r in self.abs_rows:
            self.rows.append(r.result >= r.arg)
            self.rows.append(r.result >= -r.arg)
            if next(iter(r.result.terms)) in wrong_sign:
                z = self.addVar(vtype=GRB.BINARY)
                self.rows.append(r.result <= r.arg + self.ABS_M * (1 - z))
                self.rows.append(r.result <= -r.arg + self.ABS_M * z)
        self.abs_rows = []
        return len(wrong_sign)

    def optimize(self):
        try:
            if os.environ.get("MILP_SOLVER") == "cpsat":
                self._optimize_cpsat()
            else:
                self._optimize_highs()
        except Exception as error:  # plan() would hide it
            print("[solver] error:", repr(error), file=sys.stderr)
            raise
        Model.last_info = self.info
        print("[solver]", self.info)

    def _optimize_cpsat(self):
        import cpsat_backend
        self.solution, self.info = cpsat_backend.solve(
            self, self._abs_needing_equality(),
            os.environ.get("HIGHS_TIME_LIMIT") or self.Params.TimeLimit,
            int(os.environ.get("HIGHS_THREADS", "2")), self.Params.MIPGap,
            os.environ.get("HIGHS_LOG") == "1")
        if self.solution is not None:
            self.info["worst_violation"] = self._worst_violation()

    def _worst_violation(self):
        """Largest violation of the original rows by the solution."""
        x, worst = self.solution, 0.0
        for row in self.rows:
            v = row.expr.const + sum(c * x[k] for k, c in row.expr.terms.items())
            worst = max(worst, abs(v) if row.equality else -v)
        for r in self.abs_rows:
            v = r.arg.const + sum(c * x[k] for k, c in r.arg.terms.items())
            worst = max(worst, abs(v) - x[next(iter(r.result.terms))])
        return worst

    def _optimize_highs(self):
        exact_abs = self._linearise_abs()
        n = len(self.lower)
        inf = highspy.kHighsInf
        starts, index, value, row_lo, row_up = [0], [], [], [], []
        for row in self.rows:
            for k, v in row.expr.terms.items():
                if v != 0.0:
                    index.append(k)
                    value.append(v)
            starts.append(len(index))
            row_lo.append(-row.expr.const)
            row_up.append(-row.expr.const if row.equality else inf)
        lp = highspy.HighsLp()
        lp.num_col_, lp.num_row_ = n, len(self.rows)
        cost = np.zeros(n)
        for k, v in self.objective.terms.items():
            cost[k] = v
        lp.col_cost_ = cost
        lp.offset_ = self.objective.const
        lp.col_lower_ = np.array([max(v, -inf) for v in self.lower])
        lp.col_upper_ = np.array([min(v, inf) for v in self.upper])
        lp.row_lower_ = np.array(row_lo)
        lp.row_upper_ = np.array(row_up)
        lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_ = np.array(starts)
        lp.a_matrix_.index_ = np.array(index)
        lp.a_matrix_.value_ = np.array(value)
        lp.integrality_ = [
            highspy.HighsVarType.kInteger if b else highspy.HighsVarType.kContinuous
            for b in self.binary
        ]
        h = highspy.Highs()
        h.setOptionValue("output_flag", os.environ.get("HIGHS_LOG") == "1")
        h.setOptionValue("threads", int(os.environ.get("HIGHS_THREADS", "2")))
        limit = os.environ.get("HIGHS_TIME_LIMIT") or self.Params.TimeLimit
        if limit:
            h.setOptionValue("time_limit", float(limit))
        h.setOptionValue("mip_rel_gap", float(self.Params.MIPGap))
        h.setOptionValue("mip_feasibility_tolerance",
                         max(float(self.Params.IntFeasTol), 1e-10))
        h.passModel(lp)
        h.run()
        info = h.getInfo()
        status = h.modelStatusToString(h.getModelStatus())
        found = info.primal_solution_status == 2
        self.solution = list(h.getSolution().col_value) if found else None
        self.info = {"status": status, "rows": len(self.rows), "cols": n,
                     "binaries": sum(self.binary), "exact_abs": exact_abs,
                     "objective": info.objective_function_value if found else None,
                     "bound": info.mip_dual_bound, "seconds": h.getRunTime()}


Model.last_info = {}
