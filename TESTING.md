# Testing

After the README test install, run `.venv/bin/python -m pytest -q`. Tests verify definition indexing, every graph dependency family, query intermediate nodes, direct/indirect paths, cycle safety/reporting, blast evidence, deterministic risk, mapped tests, dead candidates, HTTP/scheduled roots and the generated 50-module corpus counts. BSL itself is statically inspected only.
