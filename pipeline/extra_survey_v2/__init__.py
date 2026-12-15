"""Optional §1.3.7 open high-resolution bathymetry (0.5–4 m) index and Modal adapter.

Covers anonymous, open-licensed 1.0 m submerged elevation products discovered in
`GOAL_SPEC_V2.md` §1.3.7:
- `FR_SHOM_LITTO3D_1M` — France SHOM/IGN Litto3D® (Licence Ouverte Etalab v1.0/v2.0)
- `NL_RWS_BODEMHOOGTE_1M` — Netherlands Rijkswaterstaat 1 m (CC0 1.0)
"""

from pipeline.extra_survey_v2.cloud import SUPPORTED_PRODUCTS, iter_rasters, prepare_job

__all__ = ["SUPPORTED_PRODUCTS", "iter_rasters", "prepare_job"]
