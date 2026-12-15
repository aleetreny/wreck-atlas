#!/usr/bin/env bash
set -euo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1 PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO GDAL_NUM_THREADS=1 GDAL_CACHEMAX=128
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=1 POLARS_MAX_THREADS=2
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/pipeline/mbes"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
py="${PYTHON:-/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python}"
"$py" -B -m unittest discover -s pipeline/tests
"$py" -B -m unittest pipeline.phase1b.test_contract pipeline.unified.test_unified \
    pipeline.language_check_v2.test_eval pipeline.ports_v2.test_ports_v2 pipeline.ocean_v2.test_ocean
"$py" -B -m unittest pipeline.reefs.test_reefs pipeline.era5.test_era5 \
    pipeline.refine.test_refine pipeline.refine.test_dossiers
"$py" -B pipeline/mbes/test_mbes.py
bash pipeline/transfer/run.sh test
bash pipeline/seafloor_v2/run.sh test
bash pipeline/surface_check/run.sh test
