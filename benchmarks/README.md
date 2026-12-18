# Benchmarks

`benchmark_queries.py` compares the sequential batch runner with the two-worker
multiprocessing runner on identical, fixed-seed journey queries. It verifies
exact per-query result equality before timing, then reports the median elapsed
time for at least two workload sizes and three runs per mode.

Run from the project root:

```bash
uv run python benchmarks/benchmark_queries.py
```

Optional flags:

```bash
uv run python benchmarks/benchmark_queries.py \
  --sizes 500 2000 --runs 3 --seed 2026 --workers 2
```

The benchmark uses a deterministic 20-stop, 4-route, 32-trip timetable because
the small sample timetable is too quick for meaningful timing. Each parallel
timing includes pool creation, process startup and shutdown, so speedup is
informational: process overhead can make the parallel run slower on some
machines. Output is machine-specific.
