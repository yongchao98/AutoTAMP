# AutoTAMP in Docker

The image runs the STL planner (`PWLPlan.py`) and the code around the language model on the
CPU. It needs no OpenAI key and no Gurobi licence. No file of the repository is changed.

- Instead of Gurobi, a small adapter (`gurobi_highs/gurobipy.py`) offers the calls that
  `PWLPlan.py` makes, on two free solvers: OR-Tools CP-SAT (default) and HiGHS. The image
  does not contain the real `gurobipy`.
- Instead of GPT-4, the demo uses STL lists that we wrote by hand (`demo/scenarios.py`).
- An independent checker (`demo/stl_check.py`) tests every plan against the formula.

## Demo

```
docker build -t autotamp .
docker run --rm --network none autotamp                       # about 1 minute, 2 CPU cores
docker run --rm --network none autotamp house 1 7             # some HouseWorld types
docker run --rm --network none autotamp chip env2 --start 3 5 --bloat 0.16
docker run --rm --network none autotamp --help
```

To keep the plans, create a folder that everybody can write to and add
`-e DEMO_OUT=/out -v "$PWD/out:/out"`.

Longer runs. The time limit is for each plan, and with a time limit the results vary:

```
D="docker run --rm --network none"
$D autotamp house                                             # all 10 types, about 10 minutes
$D -e HIGHS_TIME_LIMIT=600 autotamp multi                     # Wall, Overcooked, Rover, up to 25 minutes
# the three criteria of the replication log, up to 2 hours; exit code 0 only if all are met
$D -e STRICT=1 -e MILP_SOLVER=highs -e HIGHS_TIME_LIMIT=600 autotamp all --tmax 50
```

| Variable | Meaning |
|---|---|
| `MILP_SOLVER` | `cpsat` (default) or `highs` |
| `HIGHS_TIME_LIMIT` | seconds for each plan, for both solvers (default 120) |
| `HIGHS_THREADS` | threads, for both solvers (default 2) |
| `STRICT=1` | the exit code asks for all criteria, not only for the working parts |

## The two parsers

`--parser authors` sends the STL list through `test()` of `env_and_optimize_single_agent.py`.
The default is the parser in `demo/scenarios.py`. It adds "finally" to `enter(...)` only
where no temporal operator stands above it. The price is that a list such as
`finally and enter(room6) enter(room7)` then has no plan, because it asks for both rooms at
the same moment.

```
$D autotamp house 1 --second-start                            # green, then yellow
$D autotamp house 1 --second-start --parser authors
$D --entrypoint python autotamp /autotamp/docker/demo/check_remarks.py
```

## From the instruction to the path

```
P="--entrypoint python autotamp /autotamp/docker/demo/pipeline.py"
$D $P                                                         # hand-written answers, no model
```

With your own OpenAI key (this costs money: at least four GPT-4 calls for each instruction,
most of them with a long prompt). Keep the key in a file outside this folder. It is mounted when
the container starts and is never stored in the image. The file must be readable for user id 1000.

```
K="-v $HOME/openai_key.txt:/run/openai_key:ro"
docker run --rm $K $P --key-file /run/openai_key 1 5 6        # three HouseWorld instructions
mkdir -p out && chmod 777 out
docker run --rm $K -e DEMO_OUT=/out -v "$PWD/out:/out" $P --key-file /run/openai_key --main chip
```

`--main chip` or `--main HouseWorld` runs `autotamp_single_agent.py` itself, in a temporary copy
with the settings filled in, for all the instructions in `experiment_result`. For the Chip world it takes
`env1`; `--environment env2` gives the setting of the script. `--server URL` uses another
OpenAI-compatible server. **We did not call OpenAI.** We tested these commands only with a
local server with hand-written answers and a dummy key. The code needs `openai` 0.27 and
asks for the model `gpt-4`; the option `gpt-3` uses `text-davinci-003`, which OpenAI has retired.

## With the real Gurobi

If you have a licence, install `gurobipy` in an image of your own and leave the adapter out
of the Python path. **We did not test this**, because we have no licence.

```
docker build -t autotamp-gurobi - <<'EOF'
FROM autotamp
USER root
RUN pip install --no-cache-dir gurobipy
USER demo
ENV PYTHONPATH=/autotamp:/autotamp/docker/demo
EOF
docker run --rm -v $HOME/gurobi.lic:/opt/gurobi/gurobi.lic:ro autotamp-gurobi
```

Gurobi asks for a licence that is allowed in containers (for example a WLS licence). The
licence that comes with `pip install gurobipy` is limited to small models. `MILP_SOLVER` and the
other solver variables then have no effect, and the part `pin` is skipped. `plan()` does not
print errors of `optimize()`, so a licence problem can look like "no plan".
