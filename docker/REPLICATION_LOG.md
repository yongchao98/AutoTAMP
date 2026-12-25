---
venue: ICRA
year: 2024
repo: yongchao98__AutoTAMP
url: https://github.com/yongchao98/AutoTAMP
commit: 71e5000
paper: "AutoTAMP: Autoregressive Task and Motion Planning with LLMs as Translators and Checkers"
languages: Python
ros: none
upstream_docker: none
replication_files: Dockerfile, .dockerignore, docker/README.md, docker/gurobi_highs/*.py, docker/demo/*.py
base_image: python:3.10-slim-bookworm
gpu_required: "no"
data: bundled (instructions, 10 recorded multi-agent robot paths)
demo: "The authors' STL trajectory planner on the paper's worlds, with hand-written STL instead of GPT-4 and free solvers instead of Gurobi; every plan checked by an independent STL checker"
run_command: "docker build -t osrr/yongchao98__autotamp:demo . && docker run --rm --cpus=2 -e NVIDIA_VISIBLE_DEVICES=void osrr/yongchao98__autotamp:demo"
result: partial
result_detail: "No success rate of Tables I/II reproduced (GPT-3/GPT-4 not used, no recorded answers in the repository). Pre-set criterion: FAIL (planner part passed, 9 of 10 HouseWorld types with HiGHS; multi-agent part failed with HiGHS; recorded Overcooked plan failed our rule for parked robots). Extra with CP-SAT: HouseWorld 10/10 for two starts, Wall 1.07 x and Rover (horizon 8 s) 0.93 x the recorded time sum. The published list-to-tree parser does not keep the order in 'key before door' and 'first A, then B'"
fixes: "gurobipy replaced by a thin adapter to HiGHS and OR-Tools CP-SAT; openai pinned to 0.27.8 and pointed to a local server; robot sizes and speeds of the multi-agent worlds deduced from the recorded paths; own STL list parser beside the authors'"
image_size: 878 MB
build_minutes: 2
work_minutes: 265
date: "2026-12-25"
---

## Summary

AutoTAMP asks GPT-3 or GPT-4 to translate an instruction into Signal Temporal Logic (STL). A mixed-integer planner
turns the STL into a timed path. A rule-based syntax check and a second question to the model ("does this path follow
the instruction?") correct the translation.

GPT was not used (paid), and neither was Gurobi (see Steps). **No number of Tables I and II could be reproduced or
recounted.** What was tested is everything around the language model:

- **The planner works with free solvers, but slowly for several robots.** With hand-written STL it plans all 10
  HouseWorld types from two starts, the three Chip worlds (two of them only with changed settings), Overcooked and
  Wall. Rover needed a shorter horizon (see "Additions"). An independent checker confirms the formulas.
- **The recorded multi-agent plans fit the published planner.** With sizes deduced from them, all three are feasible in
  the planner's own model, and stop being feasible when the robot is made 0.02 larger.
- **The published conversion from STL list to planner formula loses the order of events.** "Key before door" and
  "first green, then yellow" are not enforced, nor are stays and deadlines. Ten recorded paths in `myfile.txt` do keep
  the key order; they may come from an earlier program (see "Additions").
- **The result is `partial`**, and the criterion written before the first run is not met.

## Repository

- `PWLPlan.py`: planner (piece-wise linear path, big-M model, Gurobi), also for several robots.
- `env_and_optimize_single_agent.py`: worlds, prompts, STL list to formula tree (`test()`), both correction loops.
- `openai_func.py`: OpenAI calls, rule-based syntax check. The key is a placeholder (`'sk-...'`).
- `Example_results/`, `AutoTAMP_plotting.ipynb`: 10 recorded robot paths (Overcooked 3, Rover 3, Wall 4), no formulas.
- `experiment_result/`: the 100 HouseWorld and 10 Chip instructions listed there, and almost no results (see below).
- Not in the repository: the multi-agent script, SayCan and the feedback baseline, the success checkers, the
  "1400 test cases" that the paper says are published. The project page links only the paper, code and an appendix.

### What the recorded files contain

| File | Content | Useful for the tables? |
|---|---|---|
| `experiment_result/chip/gpt4-with-syntactic` | 3 result files, all "0 0 0" = no solution; one STL list | no |
| `experiment_result/chip/gpt-4-with-syntactic-semantic` | 1 result file, "no solution"; empty STL file; times | no |
| `experiment_result/myfile.txt` | 77 paths and 43 "no solution" marks, without instruction, formula or method | no |
| `Example_results` | the plans drawn in the notebook | no, one example per scenario |

## Steps

1. **Paper.** Tables I and II were read from the text and the page image of arXiv v3; the appendix came from the
   project page (example formulas in section 6, planning times in Table 2).
2. **Criterion**, written before the first run (`CRITERION.txt`), unchanged since:
   - C1: recorded plans satisfy the appendix formulas, touch no wall, and no two robots are at the same place.
   - C2: `plan()` with HiGHS solves at least one of Overcooked, Rover, Wall within 1.10 x the recorded time sum.
   - C3: `plan()` with HiGHS solves at least 8 of 10 HouseWorld types within 600 s each, all accepted by the checker.
3. **Gurobi.** `pip install gurobipy` brings an evaluation licence. Its text allows only "internal evaluation of the
   suitability of the Product" and forbids publishing benchmark results. That does not clearly cover this use, so
   the package was installed in a test image to read the terms, never run, and the image was deleted.
4. **Adapter.** `docker/gurobi_highs/gurobipy.py` offers the few calls that `PWLPlan.py` makes, on HiGHS. The planner
   file is unmodified.
5. **C2 failed with HiGHS**: no plan for any of the three scenarios in 600 s each. That verdict stays. Wall and Rover
   were posed with the appendix formulas in that run; with these the recorded plans are infeasible too (step 6), and
   CP-SAT later proved Wall infeasible with 6 segments. A repeat with the corrected formulas: again no plan in 600 s each. A second
   backend, OR-Tools CP-SAT, was then added; its results are extra. (`add_abs_equality` of ortools 9.12 gave wrong
   "infeasible" answers for expressions with a constant, so the adapter writes it out.)
6. **Parameters of the multi-agent worlds.** The script is missing, so sizes and speeds were deduced from the
   recorded paths. Check: all way-points fixed to the recorded values, only binaries free.

   | Scenario | Speed limit | bloat + size | Recorded plan feasible | Same with + 0.02 |
   |---|---|---|---|---|
   | Overcooked | 5 | 0.21 + 0.20 | yes | no |
   | Rover | 5 | 0.21 + 0.65 | yes | no |
   | Wall | 3 | 0.20 + 0.22 | yes | no |

   Two planner formulas had to differ from the appendix: Rover reports within 3 time units instead of 2, and Wall
   only reaches the goals ("finally", not "finally globally"). Rover also needs wall ends 0.05 longer than in the
   notebook.
7. **Two parsers.** The same STL lists were planned through the authors' `test()` and through a parser written here
   that adds "finally" only where no temporal operator stands above.
8. **Whole chain.** The unmodified `NL2action()` ran against a local server with scripted answers, the first one
   damaged on purpose, and against a free 7B model as a marked stand-in.

## Result

### Criterion

| Part | Result | Evidence |
|---|---|---|
| C1 recorded plans | **FAIL** (2 of 3 scenarios accepted) | `recorded.log`: in Overcooked both robots end on the same kitchen point |
| C2 multi-agent, HiGHS | **FAIL** | `multi.log`: no plan in 600 s for each scenario |
| C3 HouseWorld, HiGHS | **PASS**, 9 of 10 | `house_all_fixed.log`: type 8 without plan in 600 s; 0 rejected |

About C1: the checker assumes that a robot stays where it finished. The planner only separates robots while both are
still moving, and there the two robots keep 0.995 apart. The recorded plan is right by the planner's convention.

### HouseWorld, hand-written STL, end time of the plan in s

| Type | HiGHS, start 1 | CP-SAT, start 1 | CP-SAT, start 2 | Authors' parser, start 1 | Authors' parser, start 2 |
|---|---|---|---|---|---|
| 1 green, then yellow | 0.904 | 0.904 | 0.778 | 0.904 | 0.654, **wrong order** |
| 2 | 2.116 | 2.116 | 1.726 | 2.978 | 2.912, **wrong order** |
| 3 as 1, avoid living room | 0.904 | 0.904 | 0.778 | 0.904 | 0.654, **wrong order** |
| 4 stay 5 s | 6.506 | 6.506 | 6.076 | none (3.3 million rows) | not run |
| 5 | 1.228 | 1.228 | 1.038 | 1.228 | 1.038 |
| 6 | 1.228 | 1.228 | 1.166 | 1.876 | 1.246 |
| 7 kitchen before bathrooms | 1.600 | 1.600 | 1.084 | 1.306, **wrong order** | 1.084 |
| 8 stay 10 s | none in 600 s | 12.280 | 41.903 (not optimal) | stopped after more than 20 min | not run |
| 9 | 1.526 | 1.526 | 1.326 | 1.940 | 2.014 |
| 10 (simplified) | 2.208 | 2.178 | 1.790 | not run | not run |

All plans satisfy the formula that the planner received. The last two columns are judged by the meaning of the
instruction. Where the authors' parser plans the wrong order, the path is shorter than the best correct one.
Time limits: HiGHS 600 s, CP-SAT 120 s, authors' parser 60 s.

### Multi-agent, CP-SAT, 600 s

| Scenario | Sum of end times | Recorded | Ratio | Checker |
|---|---|---|---|---|
| Wall | 10.528 | 9.871 | 1.067 | accepted |
| Overcooked | 4.832 | 4.082 | 1.184 | formulas true; rejected because finished robots share the kitchen point |
| Rover (horizon 50 s) | no plan | 7.290 | - | - |

### Chip's Challenge, 30 segments, CP-SAT

| World | Start | Margin (bloat) | Own parser | Authors' parser |
|---|---|---|---|---|
| env1 | script's, (4.5, 2) | 0.18 | 12.658 s, all keys before doors | 12.946 s, **doors 2, 3 and 5 before their keys** |
| env2 (script's default) | script's, (4.5, 2) | 0.18 | infeasible | infeasible |
| env2 | script's, (4.5, 2) | 0.16, 0.15 | infeasible | (0.15) 10.082 s, **doors 1 and 2 before their keys** |
| env2 | key room, (3, 5) | 0.18 | infeasible | not run |
| env2 | key room, (3, 5) | 0.16 | 7.164 s, order right | not run |
| env2 | key room, (3, 5) | 0.15 | 7.385 s, order right | 12.899 s, order right |
| env3 | script's or key room | 0.18, 0.16, 0.15 | infeasible | script's start 0.18: infeasible; 0.15: no plan in 200 to 300 s |
| env3, 45 segments | key room, (3, 5) | 0.15 | 16.029 s, all 7 keys before doors | not run |

The key room is where Fig. 4(b) seems to start. The start of env2 and env3 is not given in the repository.

### Observations about the code

1. **Order, stays and deadlines are lost in `test()`** (`env_and_optimize_single_agent.py:24`). The condition
   `not (x[0:4]=='glob' and x[0:4]=='fina')` is always true, so each `enter(...)` becomes "finally enter(...)".
   - `until not_enter(door) enter(key)` becomes "avoid the door until (some day the key)", true at once.
   - `globally [0,5] enter(room)` no longer means staying; `finally [0,10] enter(room)` no longer has a deadline. Test
     with six rooms in 1 s: own parser "infeasible", authors' parser a plan of 1.552 s.
   - Changing `and` to `or` is not enough: in `until`, the token before `enter(key)` is `not_enter(door)`.
   - Is there a purpose? Yes, probably: GPT-4's recorded list `finally and enter(room6) enter(room7)` is impossible
     when read literally (both goals at once) and solvable with the extra "finally". The recorded result for that
     list is "no solution".
   - Of the 23 recorded Chip paths in `myfile.txt` that start at (4.5, 2.0), 10 reach both goals of env1 with every
     key before its door. Were the paper's runs made with an earlier parser? Not confirmed, see "Additions".
2. **The default Chip setting cannot be solved.** `autotamp_single_agent.py` selects `env2` with the start of env1. In
   env2 that start is in a room whose two doors need keys from outside. Also key 2 is about 2 cm out of reach with the
   margin 0.18 + 0.22.
3. **The semantic check loses formulas with time intervals.** `extract_list_for_semantic_check_LLM_response` stops at
   the first `]`: `['finally', 'globally [0,5]', 'enter(room4)']` is read as `['finally', 'globally [0', '5']`.
4. **The model sees the path only at way-points** (`divide_path_time_ratio=1`). A room crossed between two way-points
   is reported as road.
5. **The syntax check counts operators.** Random test, 20 000 lists: every correct list accepted; of 4 830 wrong ones
   957 pass `check_syntactic_correct` and 164 pass the stricter reverse check (shortest: `['enter(room4)', 'negation']`).
6. **`plan()` hides errors.** It catches every exception of `optimize()`, so for example a model that is too large for
   the licence also reads as "No solution found!". (Corrected: an error while the model is created, such as a missing
   licence, does leave `plan()`; there the main script skips the instruction without a message.)

### Whole chain

- **Scripted answers** (hand-written, says nothing about GPT): 3 of 3 instructions gave a path that follows the
  instruction. The damaged first answer was found by the syntax loop and corrected.
- **Stand-in model**, Qwen2.5-Coder 7B on 2 CPU cores: type 1 stopped with a `SyntaxError`, because the model put its list in a
  code fence and `ast.literal_eval` cannot read that. Its first translation was also wrong (room 2 for room 7). One
  instruction took 17 minutes, so the rest was stopped. 0 of 1; this says nothing about the paper.

### Paper against replication

| Paper | Value | Here |
|---|---|---|
| Table I, GPT-4 AutoTAMP: HouseWorld1 / HouseWorld2 / Chip | 82.5 % / 82.0 % / 87.7 % | not reproducible without GPT-4; no recorded answers to recount |
| Table II, GPT-4 AutoTAMP: Overcooked / Rover / Wall | 100 % / 79 % / 100 % | same; multi-agent script also missing |
| Appendix Table 2, planner time, HouseWorld2 (10/50/90 %) | 10/35/152 s | CP-SAT 0 to 194 s per plan, other solver and shared computer |
| Appendix Table 2, planner time, Chip | 310/732/1482 s | CP-SAT 3 s for env1; sum over the correction loops in the paper |

### Demo output (first version of the demo)

```
[recorded] cook, 2 plotted robots, sum of end times 4.082 s
[recorded] cook accepted: False
[recorded] rover, 3 plotted robots, sum of end times 7.290 s
[recorded] rover accepted: True
[recorded] wall, 4 plotted robots, sum of end times 9.871 s
[recorded] wall accepted: True
[pin] cook, wall margin 0.41: recorded plan feasible True
[pin] cook, wall margin 0.43: recorded plan feasible False
[pin] rover, wall margin 0.86: recorded plan feasible True
[pin] rover, wall margin 0.88: recorded plan feasible False
[pin] wall, wall margin 0.42: recorded plan feasible True
[pin] wall, wall margin 0.44: recorded plan feasible False
[multi] wall: 121 s
[multi] wall: no plan found
[multi] plans rejected: 0, within 10 % of the recorded sum: 0
[house] type  1 (fixed parser): 0 s, end 0.904 s, formula given to the planner: True, meaning of the instruction: True
[house] type  3 (fixed parser): 0 s, end 0.904 s, formula given to the planner: True, meaning of the instruction: True
[house] type  5 (fixed parser): 2 s, end 1.228 s, formula given to the planner: True, meaning of the instruction: True
[house] type  6 (fixed parser): 2 s, end 1.228 s, formula given to the planner: True, meaning of the instruction: True
[house] type  7 (fixed parser): 3 s, end 1.600 s, formula given to the planner: True, meaning of the instruction: True
[house] type  9 (fixed parser): 33 s, end 1.526 s, formula given to the planner: True, meaning of the instruction: True
[house] plans found 6 of 6, rejected 0
[chip] env1 (fixed parser): 4 s, end 12.658 s, meaning of the instruction: True
[demo] parts: {'recorded': False, 'pin': True, 'multi': False, 'house': True, 'chip': True} - plans saved in /tmp/autotamp_0bovpx6f
[demo] RESULT: FAIL
rc 1
```

(Solver details and per-robot lines left out.) The demo prints FAIL: C1 fails, and Wall got only 120 s here. Two runs
of the final image agree except for Wall, whose result under a time limit varies:

| Wall, CP-SAT | 120 s, run 1 | 120 s, run 2 | 140 s | 600 s |
|---|---|---|---|---|
| Sum of end times | no plan | 12.824 (rejected: two finished robots on one point) | 11.372 | 10.528 |

## Additions while preparing the pull request (2026-12-25)

**Public scripts of the planner.** The planner comes from Sun et al. (reference [23] of the paper), and their repository
`sundw2014/STLPlanning` (23f9551) has scripts for Rover, Wall and the door puzzle, with formulas written by hand.
`run_rover-2.py` uses 10 segments, speed 5 and `bloat` 0.21, and `run_wall-1.py` 6 segments, speed 3 and `bloat` 0.2,
the same values that we had deduced from the recorded paths (the robot size 0.65 of Rover is not there). The Wall script
also asks for "finally", without "globally". In the door puzzle the second part of `until` is the key without "finally",
as in our parser. What is still missing is the script that connects the multi-agent worlds to the language model.

**Horizon.** Our multi-agent runs used a horizon of 50, the default of the authors' `test()`. The public scripts use
8 (Rover) and 5 (Wall). The recorded plans stay feasible with these values. New runs, 600 s for each plan, other jobs on
the computer:

| Scenario | Horizon | CP-SAT, sum of end times | Ratio to recorded | HiGHS |
|---|---|---|---|---|
| Rover | 8 | 6.792, proven optimal, the same in 2 of 2 runs (117 and 153 s) | 0.932 | no plan |
| Overcooked | 8 | 4.368 | 1.070 | no plan |
| Wall | 5 | no plan (at 50: 10.528) | - | no plan |

So "Rover without plan" was a matter of our setting and not of the planner. A shorter horizon does not help
everywhere: for Wall it was the other way round, with one run for each value. In the Overcooked plan the formulas are true and the
robots keep 0.97 apart while both move, but the finished robots stand almost on one point (5 mm), as in the recorded plan.
The verdict of C2 does not change, because these runs came later.

**Origin of `myfile.txt`.** The 23 Chip paths from (4.5, 2.0) have a top speed of 3, while the released `test()` uses 5.
11 of them have 27 points, which are the start, the speed and the 26 segments of `run_doorpuzzle-1.py` of Sun et al. The
other 12 have 31 points (30 segments, as in the released `test()`), and in all 12 every key comes before its door. So
these paths come from another version of the program, perhaps from before the language model was connected. They say
little about the parser that was used for the paper.

**Authors' main script.** `autotamp_single_agent.py` ran in a copy with only its settings filled in (`env1`), with scripted
answers and a dummy key: 10 of 10 Chip instructions gave a path that reaches both goals and touches no wall. In 0 of 10
does every key come before its door (published parser, CP-SAT). In the first try there was "No solution found!" for
random starts, because our CP-SAT adapter stopped with an error for a start between two points of its grid, and `plan()` hid
this error. The adapter now rounds to the safe side and prints its errors.

**Default Chip world.** A flood fill on a grid of 0.01, which shares no code with the planner, confirms that from (4.5, 2)
in `env2` no key can be reached. Of ten starts in different rooms, only (3, 5) reaches all keys and goals, with `bloat`
0.16. With 0.18 key 2 is out of reach from everywhere: it needs x of at least 3.51, and the wall allows 3.49.

**Semantic check.** Tested with the unmodified function: every list with a time interval is cut at the first `]`. The list
that comes out fails the authors' own syntax check.

**Other repositories of the first author** (NL2TL, multi-agent-framework, PROMST, CodeSteer and others): no other
version of the parser or of the planner was found. Line 24 is the same since the first commit of the file.

**New demo.** It takes about one minute, prints the three criteria with unchanged limits, and its exit code covers only
the working parts (`STRICT=1` asks for all criteria). The long runs are options.

## How to reproduce

These commands are for the first version of the demo, in our fork. For the files next to this log, see
`docker/README.md`.

```
git clone -b osrr-replication https://github.com/OpenSourceRoboticsRepos/yongchao98__AutoTAMP.git
cd yongchao98__AutoTAMP
docker build -t osrr/yongchao98__autotamp:demo .
D="docker run --rm --cpus=2 -e NVIDIA_VISIBLE_DEVICES=void"
I=osrr/yongchao98__autotamp:demo
$D $I                                                                    # default demo
$D -e MILP_SOLVER=highs -e HIGHS_TIME_LIMIT=600 $I house                 # C3
$D -e MILP_SOLVER=highs -e HIGHS_TIME_LIMIT=600 $I multi                 # C2
$D -e HIGHS_TIME_LIMIT=600 $I multi                                      # CP-SAT
$D $I house 1 3 7 --parser authors --second-start
$D $I chip env1 --parser authors
$D $I chip env2 --start 3 5 --bloat 0.15
$D --entrypoint python $I /autotamp/docker/demo/pipeline.py              # scripted answers
$D --entrypoint python $I /autotamp/docker/demo/check_syntax.py
```

For a local model, start any OpenAI-compatible server that offers it under the name `gpt-4` and add
`--server <url>/v1` to `pipeline.py`.

## Limitations / notes

- The hand-written STL lists are ours. They show what the planner can do with a perfect translation, not how often a
  language model finds one. Type 10 is simplified: living room before every other room, small blue room last.
- Start and goal are the middle of the script's random areas, not random.
- Solver times are only indicative: shared computer, 2 cores. CP-SAT works on a grid of 0.0001 and its answers are
  checked against the original constraints (worst violation below 1e-13).
- One run per case, except the default demo (two runs of the final image).
- Containers ran with `--cpus=2`; no parallel compilation was needed.
- Not tried: `llm_task_plan.py` (the model writes the path itself), the 3D simulation and robot demonstrations.

## Reviewer note (2026-12-25)

- Confirmed in the source: the condition in `env_and_optimize_single_agent.py:24` compares the same four letters with `glob` and with `fina`, so it can never hold, and every `enter(...)` gets its own "finally".
- `myfile.txt` counted again with a separate script and the geometry of env1: 77 paths, 23 start at (4.5, 2.0), 11 of them reach both goals, and 10 of these take every key before its door. Nine of the ten end at the same point and time (1.39, 6.64, 21.97 s), so they are probably the same plan; this is weaker evidence for another parser version than ten different plans would be.
- Sums of the recorded end times computed again: 4.082, 7.290 and 9.871 s. Logs of the runs read: Wall 10.528 s (ratio 1.067), impossible 1 s deadline: infeasible with the parser written here, plan of 1.552 s with the published one.
- Gurobi: the package was installed in a test image to read its terms, never run, and the image was removed. All results come from HiGHS and CP-SAT.
- `partial`: planner and recorded plans were tested; no language model of the paper was called, and no success rate of the paper was checked.
