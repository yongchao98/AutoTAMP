"""The authors' unmodified code from the instruction to the path, with a model or a stand-in.

Without options, scripted_server.py plays the language model with hand-written answers.
That tests the program, and says nothing about the success rates of the paper.

--key-file FILE  use OpenAI with the key in FILE (it is read when the program runs)
--server URL     another OpenAI-compatible server that offers a model named "gpt-4"
--main DOMAIN    run autotamp_single_agent.py itself (chip or HouseWorld, all instructions)
                 instead of a few HouseWorld types
"""
import argparse
import contextlib
import io
import os
import re
import runpy
import shutil
import tempfile
import time

import openai

import env_and_optimize_single_agent as authors
import openai_func
import run_demo
import scenarios
import scripted_server
import stl_check


def one_type(n, k, props):
    folder, log, stl, failure = tempfile.mkdtemp(), io.StringIO(), None, None
    sentence, began = scripted_server.sentences("HouseWorld", n)[k], time.time()
    scripted_server.Script.calls.clear()
    with contextlib.redirect_stdout(log):
        try:
            stl = authors.NL2action(
                0, folder, sentence, start_position=list(run_demo.HOUSE_START),
                end_position=list(run_demo.HOUSE_GOAL), domain="HouseWorld")[0]
        except Exception as error:  # the authors' main script skips such cases too
            failure = repr(error)[:200]
    with open(os.path.join(run_demo.OUT, "pipeline_%d.txt" % n), "w", encoding="utf-8") as f:
        f.write(log.getvalue())
    plan = []
    path = os.path.join(folder, "myfile0.txt")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            plan = [[float(v) for v in line.split()] for line in f]
    planned = len(plan) > 3
    good = planned and stl_check.satisfied(
        stl_check.from_node(scenarios.parse(scenarios.HOUSE[n], props), 0.0), plan)
    print("[pipeline] type %d, %.0f s: path %s, follows the instruction %s, %s\n"
          "   sentence: %s\n   STL: %s"
          % (n, time.time() - began, planned, good,
             failure or [c[0] for c in scripted_server.Script.calls], sentence, stl))
    return planned, good


def main_script(domain, environment):
    """autotamp_single_agent.py in a copy with the settings of its lines 7 to 11 filled in."""
    results = os.path.join(run_demo.OUT, "experiment_result")
    for name in ("chip", "HouseWorld"):
        shutil.copytree(
            os.path.join(run_demo.ROOT, "experiment_result", name, "instr_dir"),
            os.path.join(results, name, "instr_dir"), dirs_exist_ok=True)
    with open(os.path.join(run_demo.ROOT, "autotamp_single_agent.py"), encoding="utf-8") as f:
        text = f.read()
    for pattern, value in ((r"(?m)^domain = '\w+'", "domain = %r" % domain),
                           (r"(?m)^experiment_result_dir = '[^']*'",
                            "experiment_result_dir = %r" % results),
                           (r"environment = '\w+'", "environment = %r" % environment)):
        text, count = re.subn(pattern, lambda _match, v=value: v, text)
        if count != 1:
            raise ValueError("setting not found: " + pattern)
    copy = os.path.join(tempfile.mkdtemp(), "autotamp_single_agent.py")
    with open(copy, "w", encoding="utf-8") as f:
        f.write(text)
    runpy.run_path(copy, run_name="__main__")
    print("[pipeline] results in", results)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("types", nargs="*", type=int, default=[1, 5, 6])
    parser.add_argument("--key-file")
    parser.add_argument("--server")
    parser.add_argument("--main", choices=["chip", "HouseWorld"])
    parser.add_argument("--environment", choices=["env1", "env2", "env3"], default="env1",
                        help="Chip world for --main; env2 is the setting of the authors' script")
    parser.add_argument("--paraphrase", type=int, default=0, help="0 to 9")
    args = parser.parse_args()
    if args.key_file:
        with open(args.key_file, encoding="utf-8") as f:
            openai_func.openai_api_key_name = f.read().strip()
    if args.server or not args.key_file:
        openai.api_base = args.server or scripted_server.start()
    if args.main:
        main_script(args.main, args.environment)
        return
    props = run_demo.geometry("HouseWorld", "env1")
    done = [one_type(n, args.paraphrase, props) for n in args.types]
    print("[pipeline] %d instructions, %d paths, %d follow the instruction"
          % (len(done), sum(d[0] for d in done), sum(d[1] for d in done)))


if __name__ == "__main__":
    main()
