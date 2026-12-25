"""Formulas and worlds of the paper that the demo plans in.

HouseWorld and Chip's Challenge geometry comes from the authors' NL2action(). The
multi-agent worlds are copied from AutoTAMP_plotting.ipynb; the script that planned in
them is not in the repository, so the formulas are those of the authors' appendix
(section 6). Robot sizes (bloat, size), speed limit and, for Rover, 0.05 longer wall ends
were deduced from the recorded way-points: with them the clearance rows are tight.
The public scripts run_rover-2.py and run_wall-1.py of the planner's authors
(github.com/sundw2014/STLPlanning) have the same bloat, speed limit and number of segments,
and the same Wall formula "finally" without "globally". The horizon of
Rover ("tmax", 8) is theirs too, and Overcooked has the same; for Wall the 50 of the
authors' test() found plans faster here than the 5 of that script.
The recorded plans are feasible in the planner's MILP only with two formulas that differ
from the appendix ("*_planned"): Rover reports within 3, not 2, time units (the planner
counts from the inflated goal), and Wall reaches each goal, without "globally".
"""
import re

import numpy as np

from PWLPlan import Node

A4 = np.array([[-1, 0], [1, 0], [0, -1], [0, 1]])
TMAX = 50.0


def room(n):
    return "enter(room%d)" % n


def no(n):
    return "not_enter(room%d)" % n


def conj(items):
    """Pre-order conjunction of several pre-order lists."""
    out = ["and"] * (len(items) - 1)
    for item in items:
        out += item
    return out


# 1 Kitchen  2 RestRoom2 (red)  3 MasterBedroom (green)  4 Bedroom (pink)
# 5 LivingRoom (blue)  6 ExerciseRoom (blue)  7 RestRoom (yellow)  8 DiningRoom
def visit(*rooms):
    return [["finally", room(r)] for r in rooms]


def then(first, second):
    return ["finally", "and", room(first), "finally", room(second)]


HOUSE = {
    1: then(3, 7),
    2: conj([["finally", "and", room(7), "finally", "and", room(4), "finally", room(2)],
             then(1, 2), then(8, 2)]),
    3: conj([then(3, 7), ["globally", no(5)]]),
    4: conj([["finally", "and", room(1), "finally", "and", "globally [0,5]", room(4),
              "finally", room(7)], ["globally", "and", no(5), no(6)]]),
    5: conj(visit(8, 4)),
    6: conj(visit(2, 3, 5, 6, 7, 8)),
    7: conj([["until", "and", no(2), no(7), room(1)], *visit(2, 7),
             ["globally", "and", no(5), no(6)]]),
    8: conj([["finally", "and", room(1), "finally", "and", "globally [0,10]", room(4),
              "finally", "and", room(5), "finally", room(1)],
             ["until", "and", no(5), no(6), room(4)]]),
    9: conj([*visit(1, 2, 3, 6, 7, 8, 4), ["until", no(4), room(5)]]),
    # simplified: living room before every other room, small blue room last
    10: conj([then(r, 6) for r in (1, 2, 3, 4, 7, 8)]
             + [["until", no(r), room(5)] for r in (1, 2, 3, 4, 7, 8)]),
    # not in the paper: a deadline that cannot be met (six rooms within 1 s), so the right
    # answer is "no plan"
    11: conj([["finally [0,1]", room(r)] for r in (1, 2, 3, 4, 7, 8)]),
}


def parse(tokens, prop2block):
    """Pre-order list -> Node tree; "finally"/"globally" is added to a bare
    enter/not_enter only where no temporal operator stands above it."""
    pos = 0

    def interval(token):
        m = re.search(r"\[([^\]]+)\]", token)
        if not m:
            return [0, TMAX]
        lo, hi = (s.strip() for s in m.group(1).split(","))
        return [int(lo), TMAX if hi == "infinite" else int(hi)]

    def rec(timed):
        nonlocal pos
        token = tokens[pos]
        pos += 1
        name = token.split(" ")[0]
        if name in ("and", "or"):
            return Node(name, deps=[rec(timed), rec(timed)])
        if name in ("finally", "globally"):
            return Node("F" if name == "finally" else "A", deps=[rec(True)],
                        info={"int": interval(token)})
        if name == "until":
            return Node("U", deps=[rec(True), rec(True)], info={"int": interval(token)})
        m = re.fullmatch(r"(not_)?enter\(room_?(\d+)\)", token)
        a, b = prop2block["prop_" + m.group(2)][-1]
        leaf = Node("negmu" if m.group(1) else "mu", info={"A": a, "b": b})
        if timed:
            return leaf
        return Node("A" if m.group(1) else "F", deps=[leaf], info={"int": [0, TMAX]})

    tree = rec(False)
    if pos != len(tokens):
        raise ValueError("tokens left over")
    return tree


# ---------------------------------------------------------------- multi-agent worlds
def thick(rows, half, ends=0.0):
    out = []
    for x0, x1, y0, y1 in rows:
        if x0 == x1:
            out.append((x0 - half, x1 + half, y0 - ends, y1 + ends))
        else:
            out.append((x0 - ends, x1 + ends, y0 - half, y1 + half))
    return out


def box_node(op, box):
    x0, x1, y0, y1 = box
    return Node(op, info={"A": A4, "b": np.array([-x0, x1, -y0, y1], dtype=float)})


def ev(node, b=None):
    return Node("F", deps=[node], info={"int": [0, TMAX if b is None else b]})


def alw(node):
    return Node("A", deps=[node], info={"int": [0, TMAX]})


def every(nodes):
    return Node("and", deps=nodes)


def some(nodes):
    return Node("or", deps=nodes)


def cook():
    walls = thick([(0, 0, 1, 2), (0, 0, 3, 4), (1, 1, 2, 3), (1, 1, 0, 1), (2, 2, 0, 1),
                   (3, 3, 0, 1), (3, 3, 4, 5), (4, 4, 1, 5), (1, 3, 0, 0), (0, 1, 1, 1),
                   (3, 4, 1, 1), (0, 1, 2, 2), (0, 1, 3, 3), (0, 3, 4, 4), (3, 4, 5, 5)],
                  0.05) + [(2, 3, 2, 3)]
    goals = [(.1, .9, 1.1, 1.9), (.1, .9, 3.1, 3.9), (1.1, 1.9, .1, .9), (2.1, 2.9, .1, .9)]
    kitchen = (3.1, 3.9, 4.1, 4.9)

    def spec():
        react = [some([box_node("negmu", g), ev(box_node("mu", kitchen), 3)]) for g in goals]
        return alw(every([box_node("negmu", w) for w in walls] + react))

    return {"folder": "cook", "agents": 3, "plotted": 2, "segments": 10, "vmax": 5.0, "tmax": 8.0,
            "bloat": 0.21, "size": 0.20, "walls": walls, "goals": goals, "spec": spec,
            "task": lambda g: ev(box_node("mu", g))}


def rover():
    walls = thick([(0, 0, 0, 11), (12, 12, 0, 11), (0, 12, 0, 0), (0, 12, 11, 11),
                   (3, 3, 3, 4), (3, 3, 7, 8), (9, 9, 3, 4), (9, 9, 7, 8), (6, 6, 2, 9),
                   (5, 7, 2, 2), (5, 7, 9, 9)], 0.10, 0.05)
    goals = [(.8, 2.2, .8, 2.2), (.8, 2.2, 8.8, 10.2), (9.8, 11.2, .8, 2.2),
             (9.8, 11.2, 8.8, 10.2)]
    send = [(.8, 2.2, 4.8, 6.2), (9.8, 11.2, 4.8, 6.2)]
    charge = [(4, 6, 4, 7), (6, 8, 4, 7)]

    def spec(limit=2):
        react = [some([box_node("negmu", g),
                       ev(some([box_node("mu", s) for s in send]), limit)])
                 for g in goals]
        energy = ev(some([box_node("mu", c) for c in charge]), 5)
        return alw(every([box_node("negmu", w) for w in walls] + react + [energy]))

    return {"folder": "rover", "agents": 3, "plotted": 3, "segments": 10, "vmax": 5.0, "tmax": 8.0,
            "bloat": 0.21, "size": 0.65, "walls": walls, "goals": goals, "spec": spec,
            "spec_planned": lambda: spec(3),
            "task": lambda g: ev(box_node("mu", g))}


def wall():
    walls = thick([(0, 0, 0, 4), (10, 10, 0, 4), (0, 10, 0, 0), (0, 10, 4, 4),
                   (0, 4, 2, 2), (5, 10, 2, 2)], 0.05)
    goals = [(1.5, 2.5, 3, 4), (3.5, 4.5, 3, 4), (5.5, 6.5, 3, 4), (7.5, 8.5, 3, 4)]

    def spec():
        return alw(every([box_node("negmu", w) for w in walls]))

    return {"folder": "wall", "agents": 4, "plotted": 4, "segments": 6, "vmax": 3.0, "tmax": 50.0,
            "bloat": 0.20, "size": 0.22, "walls": walls, "goals": goals, "spec": spec,
            "task": lambda g: ev(alw(box_node("mu", g))),
            "task_planned": lambda g: ev(box_node("mu", g))}


MULTI = {"cook": cook, "rover": rover, "wall": wall}
