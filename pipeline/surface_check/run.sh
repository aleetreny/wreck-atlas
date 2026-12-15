#!/bin/bash
set -eu
umask 077
ulimit -c 0
export PYTHONDONTWRITEBYTECODE=1 PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO GDAL_NUM_THREADS=1 GDAL_CACHEMAX=128
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 POLARS_MAX_THREADS=1 ARROW_NUM_THREADS=1
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/pipeline/mbes"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
git check-ignore -q data/interim/surface_check/check
test -z "$(git ls-files data/restricted/)"
p="${PYTHON:-/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python}"
test "$#" = 1
case "$1" in
    test) exec "$p" -B -m pipeline.surface_check.test ;;
    freeze|evaluate) exec "$p" -B -m pipeline.surface_check.evaluate "$1" ;;
    *) echo 'Usage: bash pipeline/surface_check/run.sh test|freeze|evaluate' >&2; exit 2 ;;
esac
