#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD/_local/deps:$PWD"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export OMP_NUM_THREADS=3 OMP_THREAD_LIMIT=3 OPENBLAS_NUM_THREADS=3 VECLIB_MAXIMUM_THREADS=3
export MKL_NUM_THREADS=3 NUMEXPR_NUM_THREADS=3 POLARS_MAX_THREADS=3 ARROW_NUM_THREADS=3
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
python=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$python" -B -m unittest pipeline.ocean_v2.test_ocean
if [[ "${1:-}" != --test ]]; then
    exec "$python" -B -u -m pipeline.ocean_v2 "$@"
fi
