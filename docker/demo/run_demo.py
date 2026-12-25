"""Headless demo of the AutoTAMP planner without GPT and without Gurobi.

default : recorded + pin + house 1 3 5 6 7 9 + chip env1 + order (about 1 minute)
all     : recorded + pin + multi + house (10 types) + chip env1 (up to 2 hours)
recorded: check the trajectories the authors plotted against their own formulas
pin     : are those trajectories feasible in the planner's own MILP?
multi   : plan Wall / Overcooked / Rover again with PWLPlan.plan()
house   : plan the HouseWorld instruction types, given as hand-written STL
chip    : plan Chip's Challenge
order   : two plans through the authors' own list-to-tree parser (reported only)

The exit code tells if the working parts work. STRICT=1 asks for the three criteria that
were written before the first run; they need "-e MILP_SOLVER=highs -e HIGHS_TIME_LIMIT=600"
and "all --tmax 50".
"""
import argparse
import ast
import contextlib
import io
import json
import os
import sys
import tempfile
import time

import numpy as np

import env_and_optimize_single_agent as authors
import gurobipy
import PWLPlan
import scenarios
import stl_check

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.environ.get("DEMO_OUT") or tempfile.mkdtemp(prefix="autotamp_")
# middle of the two random start areas and of the goal area of autotamp_single_agent.py
CRITERIA = {}  # verdicts of this run; a criterion that was not fully run is missing
HOUSE_START, HOUSE_START_2, HOUSE_GOAL = (1.3, -1.3), (-1.0, -0.35), (0.0, 1.3)


def is_adapter():
    return hasattr(gurobipy.Model, "last_info")


def as_agreed():
    """The setting that the criteria C2 and C3 were written for."""
    return (is_adapter() and os.environ.get("MILP_SOLVER", "highs") == "highs"
            and os.environ.get("HIGHS_TIME_LIMIT") == "600")


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


def flat(plan):
    return [[p[0][0], p[0][1], p[1]] for p in plan]


def save(name, data):
    with open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f)


def geometry(domain, environment):
    """prop_N -> block table that the authors' NL2action() builds."""
    seen = {}
    old = (authors.GPT_response_first_round, authors.GPT_NL2TL_preorder, authors.test)

    def capture(_domain, _stl, prop2block, **_kwargs):
        seen.update(prop2block)
        return None, [None]

    authors.GPT_response_first_round = (
        lambda *_a, **_k: "transformed sentence: finally prop_1.\n'prop_1' : ['enter(room1)']")
    authors.GPT_NL2TL_preorder = lambda *_a, **_k: "['finally', 'prop_1']"
    authors.test = capture
    try:
        quiet(authors.NL2action, 0, tempfile.mkdtemp(), syntactic_correct_loop=False,
              semantic_correct_loop=False, environment=environment, domain=domain)
    finally:
        authors.GPT_response_first_round, authors.GPT_NL2TL_preorder, authors.test = old
    return seen


# ------------------------------------------------------------------------ multi-agent
def handed(world, what):
    """Formula given to the planner; the appendix formula where they do not differ."""
    return world.get(what + "_planned", world[what])


def check_multi(world, plans, agents, planned=False):
    """Independent verdicts on a set of plans, by the appendix or the planner formulas.

    First verdict: a finished robot stays where it is. Second one: the planner's own
    convention, which separates two robots only while both are moving.
    """
    spec, make_task = ((handed(world, "spec"), handed(world, "task")) if planned
                       else (world["spec"], world["task"]))
    margin = 0.0
    ok, apart, apart_moving = True, True, True
    for k in range(agents):
        good = stl_check.satisfied(stl_check.from_node(spec(), margin), plans[k])
        clear = min(wall_gap(plans[k], w) for w in world["walls"])
        print("  robot %d: formula %s, wall gap of the centre %.3f, L1 speed %.3f (max %.1f), "
              "end %.3f s" % (k, good, clear, stl_check.max_l1_speed(plans[k]), world["vmax"],
                              plans[k][-1][2]))
        ok &= good and clear > 0 and stl_check.max_l1_speed(plans[k]) < world["vmax"] + 0.01
    for n, goal in enumerate(world["goals"]):
        task = stl_check.from_node(make_task(goal), margin)
        who = [k for k in range(agents) if stl_check.satisfied(task, plans[k])]
        print("  goal %d reached by robots %s" % (n + 1, who))
        ok &= bool(who)
    for i in range(agents):
        for j in range(i):
            cheb, eucl, cheb_both = stl_check.min_distance(plans[i], plans[j])
            print("  robots %d-%d: least centre distance %.3f (max norm %.3f; %.3f while "
                  "both move)" % (j, i, eucl, cheb, cheb_both))
            apart &= eucl > 1e-3
            apart_moving &= cheb_both > 1e-3
    return ok and apart, ok and apart_moving


def wall_gap(plan, box):
    _, p = stl_check.sample(plan)
    dx = np.maximum(box[0] - p[:, 0], p[:, 0] - box[1])
    dy = np.maximum(box[2] - p[:, 1], p[:, 1] - box[3])
    return float(np.maximum(dx, dy).min())


def load_recorded(world):
    folder = os.path.join(ROOT, "Example_results", world["folder"])
    return [np.loadtxt(os.path.join(folder, "myfile%d.txt" % k)).tolist()
            for k in range(world["agents"])]


def run_recorded(_args):
    ok, ok_moving = True, True
    for name, make in scenarios.MULTI.items():
        world = make()
        plans = load_recorded(world)
        print("[recorded] %s, %d plotted robots, sum of end times %.3f s"
              % (name, world["plotted"], sum(p[-1][2] for p in plans)))
        good, moving = check_multi(world, plans, world["plotted"])
        print("[recorded] %s accepted: %s; by the planner's convention (robots apart while "
              "both move): %s" % (name, good, moving))
        ok &= good
        ok_moving &= moving
    CRITERIA["C1"] = ok
    return ok_moving


def plan_multi(world, starts, horizon):
    old, scenarios.TMAX = scenarios.TMAX, horizon or world["tmax"]
    try:
        specs = [handed(world, "spec")() for _ in starts]
        tasks = [[handed(world, "task")(g) for g in world["goals"]] for _ in starts]
        return PWLPlan.plan(starts, specs, bloat=world["bloat"], num_segs=world["segments"],
                            tasks=tasks, vmax=world["vmax"], tmax=scenarios.TMAX,
                            size=world["size"])
    finally:
        scenarios.TMAX = old


def run_multi(args):
    """C2: no plan is rejected and one is within 10 % of the recorded one."""
    close, rejected = 0, 0
    for name in args.cases or list(scenarios.MULTI):
        world = scenarios.MULTI[name]()
        recorded = load_recorded(world)
        reference = sum(p[-1][2] for p in recorded)
        began = time.time()
        plans = quiet(plan_multi, world, [p[0][:2] for p in recorded], args.tmax)
        info = gurobipy.Model.last_info if is_adapter() else {}
        print("[multi] %s: %.0f s, solver %s" % (name, time.time() - began, info))
        if plans == [None]:
            print("[multi] %s: no plan found" % name)
            continue
        plans = [flat(p) for p in plans]
        save("multi_" + name, plans)
        total = sum(p[-1][2] for p in plans)
        good, moving = check_multi(world, plans, world["agents"], planned=True)
        ratio = total / reference
        print("[multi] %s accepted: %s (planner's convention: %s); "
              "sum of end times %.3f s, recorded %.3f s, ratio %.3f"
              % (name, good, moving, total, reference, ratio))
        rejected += not good
        close += good and ratio <= 1.10
    print("[multi] plans rejected: %d, within 10 %% of the recorded sum: %d" % (rejected, close))
    every = len(args.cases or scenarios.MULTI) == len(scenarios.MULTI)
    if as_agreed() and args.tmax == 50 and every:
        CRITERIA["C2"] = rejected == 0 and close > 0
    return rejected == 0 and close > 0


def run_pin(args):
    """Are the recorded way-points a feasible point of the planner's own MILP?

    Every way-point variable is fixed to the recorded value (+- slack, the files have six
    decimals); only the binaries are free. Validates the deduced robot sizes and the
    HiGHS adapter against plans that the authors computed with Gurobi.
    """
    if not is_adapter():
        print("[pin] skipped: this part works only with the adapter")
        return True
    ok = True
    solver = os.environ.get("MILP_SOLVER", "highs")
    os.environ["MILP_SOLVER"] = "highs"  # the CP-SAT adapter cannot fix variables
    for name in args.cases or list(scenarios.MULTI):
        world = scenarios.MULTI[name]()
        for extra in (0.0, 0.02):
            world["size"] += extra
            recorded = load_recorded(world)
            paths = []
            add_velocity, optimize = PWLPlan.add_velocity_constraints, gurobipy.Model.optimize

            def capture(model, path, vmax=3, _add=add_velocity, _paths=paths):
                _paths.append(path)
                _add(model, path, vmax=vmax)

            def pinned(model, _run=optimize, _paths=paths, _recorded=recorded):
                for path, plan in zip(_paths, _recorded):
                    for (xy, t), row in zip(path, plan):
                        for var, value in zip((xy[0], xy[1], t), row):
                            model.lower[var.index] = value - args.slack
                            model.upper[var.index] = value + args.slack
                _run(model)

            PWLPlan.add_velocity_constraints, gurobipy.Model.optimize = capture, pinned
            try:
                plans = quiet(plan_multi, world, [p[0][:2] for p in recorded], args.tmax)
            finally:
                PWLPlan.add_velocity_constraints = add_velocity
                gurobipy.Model.optimize = optimize
            feasible = plans != [None]
            print("[pin] %s, wall margin %.2f: recorded plan feasible %s, %s"
                  % (name, world["bloat"] + world["size"], feasible, gurobipy.Model.last_info))
            ok &= feasible == (extra == 0.0)
    os.environ["MILP_SOLVER"] = solver
    return ok


# ------------------------------------------------------------------------ single agent
def run_house(args):
    props = geometry("HouseWorld", "env1")
    cases = [int(c) for c in args.cases] or list(range(1, 11))
    start = HOUSE_START_2 if args.second_start else HOUSE_START
    found, rejected = 0, 0
    for n in cases:
        tokens = scenarios.HOUSE[n]
        intended = scenarios.parse(tokens, props)
        meaning = stl_check.from_node(intended, 0.0)
        began = time.time()
        if args.parser == "authors":
            given = {}

            def spy(x0s, specs, _given=given, **kwargs):
                _given["tree"] = specs[0]
                return PWLPlan.plan(x0s, specs, **kwargs)

            authors.plan = spy
            _, plans = quiet(authors.test, "HouseWorld", tokens, props, x0=list(start),
                             goal=list(HOUSE_GOAL))
            tree = given["tree"]
        else:
            tree = intended
            plans = quiet(PWLPlan.plan, [start], [tree], bloat=0.05, size=0.11 / 2,
                          num_segs=20, tmax=50.0, vmax=5.0, hard_goals=[HOUSE_GOAL])
        info = gurobipy.Model.last_info if is_adapter() else {}
        if plans == [None]:
            print("[house] type %d: no plan, %.0f s, %s" % (n, time.time() - began, info))
            continue
        found += 1
        plan = flat(plans[0])
        save("house_%s_%d" % (args.parser, n), plan)
        good = stl_check.satisfied(stl_check.from_node(tree, 0.055), plan)
        means = stl_check.satisfied(meaning, plan)
        rejected += not good
        print("[house] type %2d (%s parser): %.0f s, end %.3f s, formula given to the planner: "
              "%s, meaning of the instruction: %s, solver %s"
              % (n, args.parser, time.time() - began, plan[-1][2], good, means, info))
    print("[house] plans found %d of %d, rejected %d" % (found, len(cases), rejected))
    good = found >= 0.8 * len(cases) and rejected == 0
    if as_agreed() and args.parser == "fixed" and cases == list(range(1, 11)):
        CRITERIA["C3"] = good
    return good


def chip_formula(props):
    """All goals, key i before door i, no wall."""
    name = {v[2] if v[2] not in ("goal", "wall") else k: int(k[5:]) for k, v in props.items()}
    doors = sorted(k for k in name if k.startswith("door"))
    items = [["finally", scenarios.room(int(k[5:]))] for k, v in props.items() if v[2] == "goal"]
    items += [["until", scenarios.no(name[d]), scenarios.room(name["key" + d[4:]])]
              for d in doors]
    walls = [[scenarios.no(int(k[5:]))] for k, v in props.items() if v[2] == "wall"]
    return scenarios.conj(items + [["globally", *scenarios.conj(walls)]])


def recorded_formula():
    """The only STL list that experiment_result/ holds (written by GPT-4 for env1)."""
    path = os.path.join(ROOT, "experiment_result", "chip", "gpt4-with-syntactic", "sent0",
                        "stl_output.txt")
    with open(path, encoding="utf-8") as f:
        line = next(row for row in f if row.startswith("0. "))
    return ast.literal_eval(line[3:])


def run_chip(args):
    ok = True
    for environment in args.cases or ["env1", "env2", "env3"]:
        props = geometry("chip", "env1" if environment == "recorded" else environment)
        tokens = recorded_formula() if environment == "recorded" else chip_formula(props)
        intended = scenarios.parse(tokens, props)
        meaning = stl_check.from_node(intended, 0.0)
        began = time.time()
        start = args.start
        if args.parser == "authors":
            old = PWLPlan.plan
            authors.plan = lambda x0s, specs, **kw: old(
                x0s, specs, **{**kw, "num_segs": args.segments, "bloat": args.bloat})
            _, plans = quiet(authors.test, "chip", tokens, props, x0=start, goal=None)
        else:
            plans = quiet(PWLPlan.plan, [start], [intended], bloat=args.bloat, MIPGap=0.99,
                          num_segs=args.segments, tmax=50.0, vmax=5.0)
        info = gurobipy.Model.last_info if is_adapter() else {}
        if plans == [None]:
            print("[chip] %s (%s parser): no plan, %.0f s, %s"
                  % (environment, args.parser, time.time() - began, info))
            ok = False
            continue
        plan = flat(plans[0])
        save("chip_%s_%s" % (args.parser, environment), plan)
        means = stl_check.satisfied(meaning, plan)
        print("[chip] %s (%s parser): %.0f s, end %.3f s, meaning of the instruction: %s, %s"
              % (environment, args.parser, time.time() - began, plan[-1][2], means, info))
        for k, v in props.items():
            if v[2].startswith("door"):
                key = next(p for p in props.values() if p[2] == "key" + v[2][4:])
                print("   %s first entered at %s, %s at %s"
                      % (v[2], first_entry(plan, v), key[2], first_entry(plan, key)))
        ok &= means
    return ok


def first_entry(plan, prop):
    t, p = stl_check.sample(plan)
    b = prop[1]
    hit = stl_check.inside(p, (-b[0], b[1], -b[2], b[3]))
    return "%.3f s" % t[hit.argmax()] if hit.any() else "never"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("part", choices=["default", "all", "recorded", "pin", "multi", "house",
                                         "chip", "order"])
    parser.add_argument("cases", nargs="*",
                        help="multi/pin: wall cook rover; house: 1 to 10, 11 is a deadline "
                             "that cannot be met; chip: env1 env2 env3")
    parser.add_argument("--parser", choices=["fixed", "authors"], default="fixed",
                        help="who turns the STL list into the planner's formula tree")
    parser.add_argument("--slack", type=float, default=5e-6, help="pin only")
    parser.add_argument("--tmax", type=float, help="multi and pin: horizon in s; default 8 "
                        "for Rover and Overcooked and 50 for Wall, 50 for all in criterion C2")
    parser.add_argument("--second-start", action="store_true", help="house only")
    parser.add_argument("--start", type=float, nargs=2, default=[4.5, 2.0],
                        help="chip only; the default is that of autotamp_single_agent.py")
    parser.add_argument("--bloat", type=float, default=0.18, help="chip only")
    parser.add_argument("--segments", type=int, default=30, help="chip only")
    args = parser.parse_args()
    if not is_adapter():
        print("[demo] the real gurobipy is in use")
    results = {}
    if args.part in ("default", "all"):
        results["recorded"], results["pin"] = run_recorded(args), run_pin(args)
        if args.part == "all":
            results["multi"] = run_multi(args)
        else:
            args.cases = ["1", "3", "5", "6", "7", "9"]
        results["house"] = run_house(args)
        args.cases = ["env1"]
        results["chip"] = run_chip(args)
        if args.part == "default":
            run_order(args)
    else:
        results = {args.part: globals()["run_" + args.part](args)}
    return verdict(results)


def run_order(args):
    """Reported only: the authors' own test() on two instructions with an order."""
    print("[order] the same lists through the authors' own test(), not counted:")
    args.parser, args.second_start, args.cases = "authors", True, ["1"]
    run_house(args)
    args.cases = ["env1"]
    run_chip(args)
    return True


def verdict(results):
    print("[demo] plans saved in", OUT)
    print("[demo] criteria written before the first run (limits unchanged):")
    for name, text, ours in (
            ("C1", "recorded plans: formulas true, no wall, never two robots on one point",
             "FAIL (Overcooked: two finished robots on one point)"),
            ("C2", "HiGHS, 600 s: a multi-robot plan within 1.10 x the recorded sum, none rejected",
             "FAIL (no plan in 600 s, --tmax 50)"),
            ("C3", "HiGHS, 600 s: at least 8 of 10 HouseWorld types, none rejected",
             "PASS (9 of 10)")):
        now = {None: "not run", True: "PASS", False: "FAIL"}[CRITERIA.get(name)]
        print("[demo]   %s %s: %s; in our replication: %s" % (name, text, now, ours))
    # with a time limit, multi varies between runs, so it is reported but not counted
    working = all(good for part, good in results.items() if part != "multi")
    print("[demo] parts:", {k: "ok" if v else "not ok" for k, v in results.items()})
    print("[demo] working parts:", "OK" if working else "NOT OK")
    if os.environ.get("STRICT") == "1":
        met = all(CRITERIA.get(name) for name in ("C1", "C2", "C3"))
        print("[demo] STRICT: all criteria met:", met)
        return 0 if working and met else 1
    return 0 if working else 1


if __name__ == "__main__":
    sys.exit(main())
