# Conversational AI-DLC offline comparison

The fixture is a disposable Git repository with a Python fee function, a
committed specification and a passing baseline test. Both paths implement the
same approved fee change and add the same deterministic acceptance test.
Both exercise the real `aidlc-change` verification and provenance path.

The standalone command plans and edits through offline Gemini replay. The
conversation variant first investigates the source through the governed
adaptive loop, submits a locally reviewed plan, then retrieves the committed
status in a fresh session. The evaluation operator supplies the reviewed plan
and approval. Each pair gets fresh repositories and alternates execution order.
The runner disables Python bytecode writes in its fresh fixtures so a rapid,
same-length edit cannot reuse a timestamp-based cache from an earlier attempt.
No remote push, live provider, cloud service or paid resource is used.

## Reproduce

For the original fee results below, use the historical checkout at
`3b5b125baddbaf53bdefef7ac5ca061d88cae75d`. On Python 3.12, install A2C with its interactive extra,
pytest and the released managed provider Gemini extra.

```bash
python -m pip install '.[interactive]' pytest \
  'e2a-managed-providers[gemini-api] @ git+https://github.com/subhamviky/e2a-managed-providers.git@v0.2.3'
PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --pairs 5
PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --pairs 5 --retry
```

The second command seeds the same incorrect first edit in each path. Each
must fail verification, revert the attempted edit and reach the expected
result with one correction. CI runs one pair per scenario.

## Recorded result

Five pairs per scenario on the local Python 3.12 environment. Counts are per
run and were identical within each scenario. Times are medians covering the
command sequence after fixture creation, including local tests and commits.

| Scenario | Mode | Correct and verified | Model calls | Replay input / output tokens | Governed source reads | Edit-context builds | Workflow invocations | Median ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Approved edit | Standalone | 5/5 | 2 | 648 / 138 | 0 | 1 | 1 | 1808.19 |
| Approved edit | Conversation | 5/5 | 4 | 551 / 90 | 1 | 1 | 1 | 2102.02 |
| Seeded wrong edit | Standalone | 5/5 | 3 | 1151 / 203 | 0 | 2 | 1 | 2973.71 |
| Seeded wrong edit | Conversation | 5/5 | 5 | 1025 / 155 | 1 | 2 | 1 | 3110.07 |

Each run passed all five verification checks and used one scripted operator
review gate. Each conversational run retrieved committed status from a fresh
session. The local status read used zero model calls. The standalone variant
did not exercise session status.

The reviewed handoff avoids one planning call. The investigation and synthesis
add three calls in this fixture, so the full conversational sequence takes two
more. Correction rebuilds edit context once in either path. The source-read
column counts adaptive tool reads. It excludes internal indexing and verification
filesystem reads. Replay token values describe the fixture transport's
accounting. They do not establish provider prices or production token usage.
No paid inference cost or real human effort was measured.

This evaluation verifies a narrow, reproducible reference task. It does not
score open-ended specification quality, multi-turn requirement discovery or
live-model grounding. A larger paired dataset is needed before generalizing
performance or changing synthesis behavior.

## Inclusive quantity boundary

A second fixture updates a quantity rule to accept 10 while still rejecting
9 and accepting 11. A seeded correction first rejects 10. Both paths then
run the same existing verification and update the function and its acceptance
test. Add `--scenario inclusive-boundary` to either reproduction command.
CI also runs the boundary correction once per path.

| Scenario | Mode | Correct and verified | Model calls | Replay input / output tokens | Governed source reads | Edit-context builds | Workflow invocations | Median ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Boundary edit | Standalone | 5/5 | 2 | 694 / 177 | 0 | 1 | 1 | 6521.02 |
| Boundary edit | Conversation | 5/5 | 4 | 600 / 116 | 1 | 1 | 1 | 5953.80 |
| Seeded wrong boundary | Standalone | 5/5 | 3 | 1237 / 266 | 0 | 2 | 1 | 8004.24 |
| Seeded wrong boundary | Conversation | 5/5 | 5 | 1104 / 205 | 1 | 2 | 1 | 8340.47 |

All 20 runs passed all five verification checks. Both paths corrected the
seeded failure with one retry. The conversation recovered committed status
on every run. The newer sample includes isolated pytest bytecode caches.
Compare modes within each paired scenario. These timings do not establish a
speedup over the older fee measurements.


## Released A2C v1.8.1 comparison

Use A2C v1.8.1 at `59e8820eaad96426f55720e27a4ee94456b24985` with
Python 3.12, E2A v1.14.0, orchestration v0.2.0 and managed providers v0.2.4.

```bash
python -m pip install '.[interactive]' pytest \
  'e2a-managed-providers[gemini-api] @ git+https://github.com/subhamviky/e2a-managed-providers.git@v0.2.4'
for scenario in fee inclusive-boundary; do
  PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --scenario "$scenario" --pairs 5
  PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --scenario "$scenario" --pairs 5 --retry
done
```

Each scenario ran five pairs in fresh disposable repositories. All 40
implementations passed all five checks. All 20 conversational runs
recovered committed status in a new session. Both modes required one
scripted operator review per run and one correction in each seeded case.

| Scenario | Mode | Correct | Model calls | Replay input / output tokens | Governed source reads | Edit-context builds | Workflow invocations | Median ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Fee edit | Standalone | 5/5 | 2 | 648 / 138 | 0 | 1 | 1 | 4938.87 |
| Fee edit | Conversation | 5/5 | 3 | 469 / 78 | 1 | 1 | 1 | 5002.91 |
| Seeded fee correction | Standalone | 5/5 | 3 | 1151 / 203 | 0 | 2 | 1 | 6765.96 |
| Seeded fee correction | Conversation | 5/5 | 4 | 943 / 143 | 1 | 2 | 1 | 6960.87 |
| Boundary edit | Standalone | 5/5 | 2 | 694 / 177 | 0 | 1 | 1 | 4882.56 |
| Boundary edit | Conversation | 5/5 | 3 | 506 / 103 | 1 | 1 | 1 | 5266.95 |
| Seeded boundary correction | Standalone | 5/5 | 3 | 1237 / 266 | 0 | 2 | 1 | 6967.44 |
| Seeded boundary correction | Conversation | 5/5 | 4 | 1010 / 192 | 1 | 2 | 1 | 7111.99 |

The verified release uses one fewer model request per conversational run than
the recorded pre-reuse counts above. The conversational runs in this release
still use one additional model request compared with the standalone path.
Compare timings within each paired scenario. These timings include local tests
and commits, and the replay token counts are transport estimates. Live latency,
provider pricing, open-ended specification quality and real human effort
remain unmeasured.


## C6 typed engineering capability comparison

These fixtures use E2A v1.15.0, orchestration v0.3.0 and managed providers
v0.2.5. Run both scenarios with and without `--specialist-reads`. Each run
creates three disposable Git repository pairs and alternates the standalone
and conversational paths.

```bash
PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --pairs 3
PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --pairs 3 --specialist-reads
PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --scenario inclusive-boundary --retry --pairs 3
PYTHONPATH=. python tools/evaluate_conversational_aidlc.py --scenario inclusive-boundary --retry --pairs 3 --specialist-reads
```

All 24 implementations passed all five checks. All twelve conversation runs
recovered status from the committed verification record. Each run used one
workflow invocation and one scripted operator review. Each seeded error
required exactly one correction. The table includes the standalone arm of
the direct experiment.

| Fixture | Path | Correct | Model calls | Replay input / output tokens | Governed source reads | Edit-context builds | Median ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Fee edit | Standalone | 3/3 | 2 | 648 / 138 | 0 | 1 | 4680.51 |
| Fee edit | Conversation, direct | 3/3 | 3 | 486 / 78 | 1 | 1 | 4811.91 |
| Fee edit | Conversation, specialist | 3/3 | 3 | 486 / 78 | 1 | 1 | 4837.23 |
| Seeded boundary correction | Standalone | 3/3 | 3 | 1237 / 266 | 0 | 2 | 6322.05 |
| Seeded boundary correction | Conversation, direct | 3/3 | 4 | 1028 / 192 | 1 | 2 | 6354.24 |
| Seeded boundary correction | Conversation, specialist | 3/3 | 4 | 1028 / 192 | 1 | 2 | 6733.42 |

The local specialist adds no model request or extra repository read compared
with direct logical selection. Both modes run the existing reviewed change
workflow. Timing covers local tests and commits. Replay token counts and local
timings do not estimate live latency or provider prices.
