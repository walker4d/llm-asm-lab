#!/usr/bin/env bash
# Phase 1 baseline. NOTE history: first 1G pass ran p128+p1k (rows kept in results.csv); p4k @1G thrashed (see notes) so it was
# re-run alone with 1 run + 300 s timeout. Then quality @1G, then everything @2G.
cd "$(dirname "$0")"
python3 run_bench.py --config baseline --mem 1G --sets speed --items p4k --runs-big 1 --timeout 300
python3 run_bench.py --config baseline --mem 1G --sets quality
python3 run_bench.py --config baseline --mem 2G --sets speed,repeat,nonrepeat,fidelity,quality --runs-big 3 --timeout 420
echo BASELINE_DONE
