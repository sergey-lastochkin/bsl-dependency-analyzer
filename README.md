# 1C Change Impact Analyzer

## What

Dependency-free Python static analyzer for synthetic BSL exports. It indexes procedures/functions, calls, query blocks, metadata/register access and HTTP/scheduled entrypoints, then computes impact paths, blast radius, risk evidence, regression-test recommendations, cycles and dead-code candidates.

## Why

Text search sees references but not direction or transitive reachability. Release decisions need typed dependencies, cycle-safe traversal and evidence from entrypoints, writes and test mappings. This project makes those heuristics explicit without pretending to be the 1C compiler.

## Architecture

- Heuristic BSL module parser/indexer with source evidence and confidence.
- Typed graph: `DIRECT`, materialized `INDIRECT`, `QUERY`, `METADATA`, `WRITE`, `READ`, `HTTP_ENTRYPOINT`, `SCHEDULED_ENTRYPOINT`.
- Reverse traversal for impact/blast paths and deterministic risk scoring.
- Regression-test coverage map, cycle detection and dead-candidate analysis.
- Executable synthetic corpus generator, not a committed fixture blob.

## Key engineering decisions

- Forward calls use placeholders that are upgraded when definitions are parsed.
- Query blocks are intermediate graph nodes; dynamic construction lowers confidence.
- Indirect edges are materialized separately so direct evidence is preserved.
- Traversal tracks visited nodes and terminates safely on cycles.
- Risk is prioritization evidence, never an automated release approval.

## Run

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
.venv/bin/python scripts/generate_fixture.py --output fixtures/generated
```

The generator creates 50 modules, 150 procedures/functions, 30 metadata objects and 40 query blocks.

## Test

```bash
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

The suite covers direct/indirect/cyclic calls, query and metadata edges, register read/write, HTTP/scheduled entrypoints, blast paths, risk, test selection, dead candidates and the full generated-corpus contract.

## Limitations

- BSL is not runtime-tested on a 1C platform.
- Dynamic dispatch, preprocessor branches, extension merge order and complete configuration XML are outside this heuristic parser.
- Dead-code output is candidate evidence because reflection and external entrypoints may be invisible.
