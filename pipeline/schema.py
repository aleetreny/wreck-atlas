"""Release allowlist and numeric statistics derived from actual Parquet column chunks."""

import math
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

# An unknown file in a public output directory is a build failure, even when
# it has a supported extension. The gallery is enumerated from the verified index.
FIXED = {
    "core": {
        *(f"ocean_r{l}.parquet" for l in range(2, 6)),
        "clusters.parquet",
        "credits.json",
        "gallery.parquet",
        "gallery.json",
        "globalwrecks.duckdb",
        "globalwrecks.parquet",
        "globalwrecks.geo.parquet",
        "observations.parquet",
        "observed_reference_r4.parquet",
        "ports.json",
        "ports.parquet",
        "routes.json",
        "routes.parquet",
        "surveys.parquet",
        "wrecks.pmtiles",
    },
    "abyss": {
        "column.json",
        "column.parquet",
        "models.json",
        "models.parquet",
        "ships.json",
    },
    "context_by_sa": {"ports.geo.parquet", "routes.geo.parquet"},
    "satellites": {
        "wikidata.parquet",
        "mass_by_sa.parquet",
        "retired_ukho.parquet",
        "shom_by_sa.parquet",
        "unlocated.parquet",
        "alaska_events.parquet",
        "documents_by3.parquet",
        "documents_by4.parquet",
        "documents_cc0.parquet",
        "documents_pd_us.parquet",
        "documents_ogl_ca.parquet",
        "norway_nlod.parquet",
    },
    "ocean": {
        "lgcp_coefficients.parquet",
        "lgcp_coefficients.json",
        "ocean_basin_summary.json",
        "ocean_h3_r2_lgcp.parquet",
        "ocean_h3_r3_lgcp.parquet",
        "ocean_h3_r4_lgcp.parquet",
        "ocean_h3_r5_coastal_lgcp.parquet",
        "ocean_era_models_h3_r4.parquet",
        "ocean_top_blind_spots.json",
        "validation_summary.json",
        "MANIFEST.json",
    },
}


def permitted(entries):
    keys = {(row["source"], str(row["source_id"])) for row in entries}
    if len(keys) != len(entries):
        raise ValueError("Non-unique chart key")
    allowed = {
        Path(group, name).as_posix() for group, files in FIXED.items() for name in files
    }
    allowed.add("gallery/index.json")
    for item in entries:
        directory = item.get("directory", "gallery")
        if directory not in {"gallery", "gallery_fl", "gallery_extra"}:
            raise ValueError("Unrecognized gallery batch")
        allowed.add(directory + "/index.json")
        if item["chart_context_only"] is not True:
            raise ValueError("Non-chart gallery entry")
        for key, suffix in [("cog", ".tif"), ("png", ".png"), ("profile", ".json")]:
            name = item[key]
            path = Path(directory, name)
            if (
                path.parent != Path(directory)
                or path.suffix != suffix
                or path.as_posix() in allowed
            ):
                raise ValueError("Invalid or repeated gallery asset")
            allowed.add(path.as_posix())
    return allowed


def describe(file):
    parquet = pq.ParquetFile(file)
    meta = parquet.metadata
    schema = parquet.schema_arrow
    details = {}
    lookup = (
        {meta.row_group(0).column(j).path_in_schema: j for j in range(meta.num_columns)}
        if meta.num_row_groups
        else {}
    )
    for field in schema:
        if field.name not in lookup:
            continue
        groups = [
            meta.row_group(i).column(lookup[field.name]).statistics
            for i in range(meta.num_row_groups)
        ]
        if not groups or any(g is None for g in groups):
            continue
        facts = {}
        if all(g.has_null_count for g in groups):
            facts["nulls"] = sum(g.null_count for g in groups)
        if pa.types.is_integer(field.type) or pa.types.is_floating(field.type):
            blocks = [g for g in groups if g.has_min_max]
            if blocks:
                low = min(g.min for g in blocks)
                high = max(g.max for g in blocks)
                if not math.isfinite(low) or not math.isfinite(high):
                    raise ValueError(f"Non-finite bounds in {file.name}.{field.name}")
                facts.update(min=low, max=high)
        if facts:
            details[field.name] = facts
    return dict(
        rows=meta.num_rows,
        fields={field.name: str(field.type) for field in schema},
        statistics=details,
    )
