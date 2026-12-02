#!/usr/bin/env bash
# Trick configs. Use --flags="..." (with =). Currently every one reports NOT RUNNABLE YET: runner has no such flags.
cd "$(dirname "$0")"
python3 run_bench.py --config kv8      --flags="--kv8"
python3 run_bench.py --config sparse25 --flags="--sparsity 0.25"
python3 run_bench.py --config draft    --flags="--draft lookup"
python3 run_bench.py --config reflex   --flags="--reflex 2.5"
python3 run_bench.py --config all      --flags="--kv8 --sparsity 0.25 --draft lookup --reflex 2.5"
python3 judge.py
