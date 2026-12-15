#!/bin/sh
# From the project root. All numerical libraries use a single compute thread.
set -eu
umask 077
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps"
export PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO GDAL_NUM_THREADS=1 GDAL_CACHEMAX=128
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1 ARROW_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/data/restricted/transfer"
git check-ignore -q data/restricted/transfer/test
test -z "$(git ls-files data/restricted/)"
test ! -L data/restricted
for d in data/restricted/transfer data/interim/transfer data/raw/transfer; do
    test ! -L "$d"
    mkdir -p "$d"
done
p="${PYTHON:-/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python}"
case "$1" in
    fetch|gallery|trial|verify|test) exec "$p" -B -m pipeline.transfer."$@" ;;
    *) exit 2 ;;
esac
