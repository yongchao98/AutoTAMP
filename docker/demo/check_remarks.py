"""Small tests behind the remarks and the first question of the pull request."""
import contextlib
import io
import re

import env_and_optimize_single_agent as authors
import gurobipy
import openai_func
import PWLPlan
import run_demo
import scenarios


def corrected_extract(s):
    """extract_list_for_semantic_check_LLM_response() with the two lines of remark 1."""
    match = re.search(r'STL:\s*\[(.*)\]', s)
    return re.findall(r"'([^']*)'", match.group(1)) if match else []


def intervals():
    print("[1] list read from the answer of the semantic check")
    for tokens in (["finally", "enter(room4)"], ["finally [0,10]", "enter(room4)"],
                   ["finally", "globally [0,5]", "enter(room4)"]):
        answer = "The path follows the instruction.\nSTL: " + str(tokens)
        for name, function in (
                ("published", openai_func.extract_list_for_semantic_check_LLM_response),
                ("corrected", corrected_extract)):
            got = function(answer)
            print("   %s %s: %s" % (name, "right" if got == tokens else "WRONG", got))


def chip_env2():
    print("[2] env2 of the Chip world, for several starts and margins")
    props = run_demo.geometry("chip", "env2")
    for start in ([4.5, 2.0], [3.0, 5.0]):
        for bloat in (0.18, 0.16):
            tree = scenarios.parse(run_demo.chip_formula(props), props)
            plans = run_demo.quiet(PWLPlan.plan, [start], [tree], bloat=bloat, MIPGap=0.99,
                                   num_segs=30, tmax=50.0, vmax=5.0)
            print("   start %s, bloat %.2f: %s" % (
                start, bloat, "no plan (%s)" % gurobipy.Model.last_info["status"]
                if plans == [None] else "plan, end %.3f s" % run_demo.flat(plans[0])[-1][2]))


def hidden_error():
    print("[3] an error raised by the solver, as for a model too large for the licence")
    props = run_demo.geometry("HouseWorld", "env1")
    original = gurobipy.Model.optimize

    def fails(_model):
        raise gurobipy.GurobiError("Model too large for size-limited license")

    gurobipy.Model.optimize = fails
    text = io.StringIO()
    try:
        with contextlib.redirect_stdout(text):
            _, plans = authors.test("HouseWorld", scenarios.HOUSE[5], props,
                                    x0=[1.3, -1.3], goal=[0.0, 1.3])
    finally:
        gurobipy.Model.optimize = original
    print("   test() returns %s, error shown: %s" % (plans, "license" in text.getvalue()))


def formula(node, names):
    if node.op in ("mu", "negmu"):
        return ("not " if node.op == "negmu" else "") + names[tuple(node.info["b"])]
    name = {"F": "finally", "A": "globally", "U": "until"}.get(node.op, node.op)
    if node.op in "FAU" and list(node.info["int"]) != [0, scenarios.TMAX]:
        name += str(node.info["int"])
    return name + "(" + ", ".join(formula(d, names) for d in node.deps) + ")"


def trees():
    print("[Q1] formula that reaches the planner")
    props = run_demo.geometry("HouseWorld", "env1")
    names = {tuple(v[-1][1]): "room" + k[5:] for k, v in props.items()}
    original = authors.plan
    for tokens in (scenarios.HOUSE[1], ["until", "not_enter(room6)", "enter(room1)"],
                   ["finally [0,10]", "enter(room4)"],
                   ["finally", "and", "enter(room6)", "enter(room7)"]):
        given = []
        authors.plan = lambda _x0s, specs, _given=given, **_kw: _given.append(specs[0]) or [None]
        run_demo.quiet(authors.test, "HouseWorld", tokens, props)
        print("   %s\n      published: %s\n      option   : %s" % (
            tokens, formula(given[0], names), formula(scenarios.parse(tokens, props), names)))
    authors.plan = original


if __name__ == "__main__":
    intervals()
    chip_env2()
    hidden_error()
    trees()
