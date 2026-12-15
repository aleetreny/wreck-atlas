-- DuckDB. Run inside the extracted Parquet edition. No extensions needed.
-- The record count is greater than the entity count.
SELECT record_kind, count(*) AS entities, sum(n_records) AS records,
       count(year_for_filter) AS dated, count(name) AS named
FROM 'tables/entities.parquet' GROUP BY 1 ORDER BY 1;

-- Do the two half-centuries change order after a map filter?
SELECT source, 50 * (reported_year_sunk // 50) AS first_year,
       count(*) AS records, count(*) FILTER (coord_precision='exact') AS located
FROM 'tables/observations.parquet'
WHERE source IN ('WIID', 'AUCHD') AND reported_year_sunk BETWEEN 1850 AND 1949
GROUP BY 1,2 ORDER BY 1,2;

-- Compare claims on the same loss. Missing values are unknown.
SELECT o.source, o.reported_year_sunk, o.reported_length_m, o.depth_m, o.attribution
FROM 'tables/observations.parquet' o JOIN 'tables/entities.parquet' e USING(wreck_id)
WHERE e.wreck_id='gw_599f571e6c9bc6d1cb3e' ORDER BY 1;

-- Ports in intended voyages. No ship tracks or geodesic intersections.
SELECT a.name AS departure, b.name AS destination, count(*) AS journeys
FROM 'tables/voyages.parquet' v JOIN 'tables/entities.parquet' e USING(wreck_id)
JOIN 'tables/ports.parquet' a ON v.origin_id=a.port_id
JOIN 'tables/ports.parquet' b ON v.destination_id=b.port_id
WHERE e.record_kind='wreck_site' AND e.coord_precision='exact'
GROUP BY a.port_id,b.port_id,a.name,b.name ORDER BY 3 DESC,1,2 LIMIT 10;

-- Look up a source document for a chosen vessel attribute.
SELECT e.name, e.length_m, o.rid, o.source_url, o.model_fields
FROM 'tables/entities.parquet' e JOIN 'tables/observations.parquet' o
ON COALESCE(json_extract_string(e.lineage, '$.length_m'), e.anchor)=o.rid
WHERE e.name='TAYLEUR' ORDER BY 3;
