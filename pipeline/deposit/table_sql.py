"""Deliberate projections. Never copy a whole backend table into a deposit."""

QUERIES = {
    "entities": """
    SELECT wreck_id, anchor, record_kind, n_sources, n_records, coord_precision,
           CASE WHEN record_kind='wreck_site' THEN basin END AS basin,
           safe_name(name) AS name, year_for_filter::INT AS year_for_filter,
           year_disagreement, year_outside_interval, length_m, depth_m,
           discovery_year::INT AS discovery_year, year_built::INT AS year_built,
           propulsion_type, cause_primary, cause_secondary, has_route_conflict,
           filter_lineage(lineage) AS lineage
    FROM e ORDER BY wreck_id""",
    "observations": """
    SELECT rid, wreck_id, source, source_url, license, license_raw,
           coalesce(license_url, terms) AS rights_reference, attribution,
           CASE WHEN source='HERITAGE' THEN provider END AS upstream_credit,
           is_primary_official, is_anchor, record_kind, coord_precision, safe_name(name) AS reported_name,
           reported_year_sunk::INT AS reported_year_sunk,
           reported_length_m, depth_m, to_json(model_fields)::VARCHAR AS model_fields
    FROM o JOIN source_terms USING(source) ORDER BY source,rid""",
    "voyages": """
    SELECT r.wreck_id, coalesce(json_extract_string(e.lineage,'$.origin_port'),e.anchor) AS rid,
           r.origin_id, r.destination_id, r.origin_method, r.destination_method,
           r.origin_confidence, r.destination_confidence
    FROM r JOIN e USING(wreck_id) ORDER BY r.wreck_id""",
    "ports": """
    SELECT port_id, name, country, gazetteer, license, feature FROM p
    WHERE port_id IN (SELECT origin_id FROM r UNION SELECT destination_id FROM r)
    ORDER BY port_id""",
    "source_coverage": """
    SELECT source, count(*) AS records, count(DISTINCT wreck_id) AS entities,
           count(reported_year_sunk) AS dated, count(*) FILTER(coord_precision='exact') AS exact,
           count(*) FILTER(coord_precision='unlocated') AS unlocated
    FROM o GROUP BY source ORDER BY source""",
    "evidence": """
    SELECT wreck_id, count(*) AS windows,
           count(*) FILTER(source_kind='multibeam') AS multibeam,
           count(*) FILTER(source_kind='multibeam' AND NOT partial_coverage) AS supported,
           count(*) FILTER(source_kind='multibeam' AND NOT partial_coverage AND has_exact_coords) AS exact_supported
    FROM g GROUP BY wreck_id ORDER BY wreck_id""",
}
DONORS = {
    "name",
    "length_m",
    "depth_m",
    "discovery_year",
    "year_built",
    "loss_date",
    "propulsion_type",
    "cause_primary",
    "origin_port",
}
