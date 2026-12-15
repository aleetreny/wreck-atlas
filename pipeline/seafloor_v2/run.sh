#!/bin/bash
set -eu
umask 077
export PYTHONDONTWRITEBYTECODE=1 PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO GDAL_NUM_THREADS=1 GDAL_CACHEMAX=128
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 POLARS_MAX_THREADS=1 ARROW_NUM_THREADS=1
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/pipeline/mbes"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export TMPDIR="$PWD/data/restricted/seafloor_v2"
test ! -L data && test ! -L data/restricted && test ! -L "$TMPDIR" || exit 1
git check-ignore -q data/restricted/seafloor_v2/check
test -z "$(git ls-files data/restricted/)"
mkdir -p "$TMPDIR"
p="${PYTHON:-/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python}"
case "${1:-}" in
    test|prepare|evaluate) exec "$p" -B -m pipeline.seafloor_v2."$@" ;;
    *) echo 'Usage: bash pipeline/seafloor_v2/run.sh test|prepare|evaluate' >&2; exit 2 ;;
esac
