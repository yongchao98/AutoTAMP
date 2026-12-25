# AutoTAMP (ICRA 2024): STL planner and rule-based checkers, headless, CPU only.
# No OpenAI key and no Gurobi licence are needed: OR-Tools CP-SAT or HiGHS replaces Gurobi
# through docker/gurobi_highs/, and hand-written STL replaces the GPT-4 translation.
#
#   docker build -t autotamp .
#   docker run --rm --network none autotamp            # default demo
#   docker run --rm --network none autotamp --help     # other parts, see docker/README.md
FROM python:3.10-slim-bookworm

RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libc6-dev libcdd-dev libgmp-dev \
 && rm -rf /var/lib/apt/lists/*

# openai 0.27.x: the code uses the API that was removed in 1.0
RUN pip install --no-cache-dir --retries 10 --timeout 60 \
      numpy==1.26.4 matplotlib==3.8.4 highspy==1.11.0
RUN pip install --no-cache-dir --retries 10 --timeout 60 \
      openai==0.27.8 pycddlib==2.1.8.post1 pypoman==1.0.0

# second free solver, much faster here at finding a first plan
RUN pip install --no-cache-dir --retries 10 --timeout 60 ortools==9.12.4544

WORKDIR /autotamp
COPY . /autotamp
ENV PYTHONPATH=/autotamp/docker/gurobi_highs:/autotamp:/autotamp/docker/demo \
    MILP_SOLVER=cpsat HIGHS_TIME_LIMIT=120 MPLBACKEND=Agg PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

RUN useradd --create-home demo
USER demo
WORKDIR /home/demo
ENTRYPOINT ["python", "/autotamp/docker/demo/run_demo.py"]
CMD ["default"]
