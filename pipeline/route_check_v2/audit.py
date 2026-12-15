"""Offline observation-level route diagnostics. Only aggregates and internal IDs leave memory."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest
from pathlib import Path
import re

import duckdb


FILES = {
    "f": "_local/phase1b/check-fields.parquet",
    "o": "data/interim/unified/observations.parquet",
    "p": "data/interim/ports_v2/ports_v2_preview.parquet",
    "meta": "data/interim/ports_v2/ports_meta.parquet",
    "regions": "data/interim/ports_v2/admin1.parquet",
    "cities": "data/interim/ports_v2/cities_index.parquet",
}


def inputs():
    result = {}
    for table, path in FILES.items():
        with Path(path).open("rb") as handle:
            result[table] = file_digest(handle, "sha256").hexdigest()
    return result


def prepare(db):
    for table, path in FILES.items():
        db.execute(f"CREATE VIEW {table} AS FROM '{path}'")
    for table, key in (("o", "rid"), ("f", "rid"), ("p", "port_id")):
        n, distinct = db.sql(f"SELECT count(*), count(distinct {key}) FROM {table}").fetchall()[0]
        print(table, n, distinct)
        if n != distinct:
            raise ValueError(f"{table} contains null or duplicate keys")
    db.execute(r"""
        CREATE MACRO km(u,v,w,z) AS 12742*asin(sqrt(least(1.0,
            pow(sin(radians(u-w)/2),2)+cos(radians(u))*cos(radians(w))*pow(sin(radians(v-z)/2),2))));
        CREATE VIEW j AS
          SELECT f.*, o.source, o.name, o.lat, o.lon, o.narrative, o.origin_hint, o.destination_hint,
            o.record_kind, o.coord_precision, o.has_exact_coords,
            origin_id IS NOT NULL AND destination_id IS NOT NULL AND origin_id<>destination_id AS ok,
            coalesce(list_contains(model_fields,'origin_port'),false) AS mo,
            coalesce(list_contains(model_fields,'destination_port'),false) AS md,
            json_extract_string(evidence,'$.origin_port') AS eo,
            json_extract_string(evidence,'$.destination_port') AS ed
          FROM f JOIN o USING(rid);
        CREATE VIEW r AS
          SELECT *, coalesce(starts_with(eo,'source:') AND starts_with(ed,'source:'), false) AS structured,
            lat IS NOT NULL AND lon IS NOT NULL AS located,
            origin_confidence>=0.90 AND destination_confidence>=0.90 AS high
          FROM j WHERE ok;
        CREATE VIEW ends AS
          SELECT rid,source,origin_port AS label,origin_method AS meth,origin_id AS pid,
                 origin_confidence AS conf,origin_hint AS hint,'O' AS side,destination_id AS other,ok
          FROM j UNION ALL
          SELECT rid,source,destination_port,destination_method,destination_id,
                 destination_confidence,destination_hint,'D',origin_id,ok FROM j;
    """)
    if db.sql("""SELECT (SELECT count(*) FROM j)<>(SELECT count(*) FROM f)
                    OR (SELECT count(*) FROM j)<>(SELECT count(*) FROM o)""").fetchall()[0][0]:
        raise ValueError("Observation and field keys are different")


def literal(name):
    return r"(?<!\w)" + re.escape(name) + r"(?!\w)"


def explicit(a, b, text):
    """Check a limited English grammar in both orders, independently of the selected span."""
    start = r"\b(?:FROM|PASSAGE|LEFT|LEAVING|DEPARTED|SAILED|EN[ -]?ROUTE|VOYAGE|BOUND) (?:THE )?"
    end = r"\b(?:BOUND|EN[ -]?ROUTE) (?:TO|FOR) (?:THE )?"
    return bool(
        re.search(start + literal(a) + r",? (?:BOUND )?(?:TO|FOR) (?:THE )?" + literal(b), text)
        or re.search(end + literal(b) + r",? FROM (?:THE )?" + literal(a), text)
    )


def norm(value):
    return " ".join((value or "").upper().split())


def inspect_text(db, flags):
    rows = db.sql("""SELECT rid, source, origin_port, destination_port, narrative, eo, mo
                     FROM r WHERE NOT structured ORDER BY rid""")
    for rid, src, a, b, narrative, ev, model in rows.fetchall():
        text, span = norm(narrative), norm(ev)
        if not span or not (a and b):
            flags["span_missing"].add(rid)
            continue
        pre, match, post = text.partition(span)
        if not match:
            flags["span_missing"].add(rid)
            continue
        if explicit(b, a, text):
            flags["reverse_text"].add(rid)
        if re.match(r"^[, ]*VIA\b", post):
            flags["via_after"].add(rid)
        if re.match(r"^[, ]*LAST FROM\b", post):
            flags["last_from"].add(rid)
        if re.match(r"^[, ]*OR\b", post):
            flags["alternative"].add(rid)
        if re.search(r"\bVIA\b", a + " " + b):
            flags["via_label"].add(rid)
        if explicit(a, b, text):
            flags["explicit"].add(rid)
            continue
        if not model:
            continue
        # Deliberately source-specific screens for review, never automatic error labels.
        if src == "WIID":
            departure = r"\b(?:FROM|FRM|FORM|LEFT|DEPART(?:ING|ED)|LEAVING|SAILED|SAILING|PASSAGE) (?:THE )?"
            if not re.search(departure + literal(a), text):
                flags["role_WIID"].add(rid)
        elif src == "BOEM_AK":
            rescue = r"\b(?:TOW(?:ED|ING)?|WRECKING|RESCUE|SALVAGE|REPAIRS?|AIRLIFTED|CREW|EVACUATED|TOOK THEM|LIMP|PATCHED|RETURN TO|BROUGHT TO)\b"
            if re.search(rescue, pre[-42:] + span) and not re.search(r"\bLEFT $", pre):
                flags["role_BOEM_AK"].add(rid)
        elif src == "RAA":
            if re.search(r"\b(?:SÅLD\w*|KÖP\w*|INKÖPT\w*|HEMORT|ÄGARE|REDARE|REDERI|REDERIET|SKEPPSREDARE|OMDÖPT)\b", span):
                flags["role_RAA"].add(rid)
        elif src == "AUCHD":
            if re.search(r"\b(?:SOLD|PURCHASED|BUILT|OWNED|OWNER|BELONGING|LICENCE|TRADE|TRADED|FERRY|RUN|SERVICE|PILOT)\b",
                         pre[-45:] + span + post[:10]):
                flags["role_AUCHD"].add(rid)
        elif src == "UKHO":
            if re.search(r"\b(?:PASSAGE|MINE|SOLD|OWNED|SANK|BOUGHT|COMPANY|ENGINE|TORPEDOED|BUILT)\b", span):
                flags["role_UKHO"].add(rid)


def recover(db, list_ids):
    # In-sample reuse of spelling support estimates review yield, never validates a port.
    known = defaultdict(set)
    for label, pid in db.sql("""SELECT label,pid FROM ends WHERE source='NMHR'
                               AND pid IS NOT NULL AND meth NOT LIKE '%qualified%'""").fetchall():
        known[label].add(pid)
    recovered = set()
    for side, tag in (("O", "VESSEL"), ("D", "ST")):
        counts, candidates = Counter(), set()
        for rid, ev, narrative, other in db.execute("""
            SELECT e.rid,j.eo,j.narrative,e.other FROM ends e JOIN j USING(rid)
            WHERE e.source='NMHR' AND e.side=? AND e.label=? AND e.pid IS NULL AND e.other IS NOT NULL
        """, [side, tag]).fetchall():
            counts["eligible"] += 1
            text, span = norm(narrative), norm(ev)
            i = text.find(span)
            if i < 0:
                continue
            if side == "O":
                m = re.search(r"\b(?:EN[ -]?ROUTE|BOUND|PASSAGE|VOYAGE) FROM (?:THE )?([A-ZÀ-Ž \-’']{2,52}?) (?:TO|FOR) ", span)
            else:
                m = re.match(r"(ST)\. ([A-ZÀ-Ž'\-]+)(?=[,.;:]|$| (?:WITH|IN|CARRYING|LADEN|ON|WHEN|WHILE|WHILST|SHE|FOR|VIA|AND|AT|AS|TO|THE)\b)",
                             text[i + len(span) - 2:])
            if m:
                counts["parsed"] += 1
                label = " ".join(m.groups())
                if len(known.get(label, set())) == 1 and other not in known[label]:
                    candidates.add(rid)
        print("recover", side, dict(counts), len(candidates), sorted(candidates)[:None if list_ids else 2])
        recovered.update(candidates)
    print("recover union", len(recovered))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", action="store_true", help="Print every review and recovery rid")
    parser.add_argument("--final", action="store_true", help="Use final fields and gazetteer")
    args = parser.parse_args()
    if args.final:
        FILES.update(f="data/interim/phase1b/fields.parquet", p="data/interim/phase1b/ports.parquet")
    hashes = inputs()
    print("sha256", hashes, "duckdb", duckdb.__version__)
    db = duckdb.connect(":memory:", config={"threads": 2, "temp_directory": "",
                        "autoinstall_known_extensions": False, "autoload_known_extensions": False})
    prepare(db)

    def show(key, sql):
        print(key, db.sql(sql).fetchall())

    show("counts", """SELECT count(*),count(text_hash),count(distinct text_hash),count(confidence),
           count(origin_port),count(destination_port),count(origin_id),count(destination_id),
           count(*) FILTER(origin_port IS NOT NULL AND destination_port IS NOT NULL),
           sum(ok),count(*) FILTER(origin_id=destination_id),count(*) FILTER(destination_method='round_trip_unresolved')
           FROM j""")
    show("routes", """SELECT count(*),count(distinct (origin_id,destination_id)),sum(located),
           sum(has_exact_coords),sum(high),sum(mo<>md),count(intermediate_ports) FROM r""")
    show("model, structured, other, split evidence, missing evidence", """
        SELECT sum(mo AND md),sum(structured),sum(NOT mo AND NOT md AND NOT structured),
        sum(mo AND md AND eo<>ed),sum(eo IS NULL OR ed IS NULL) FROM r""")
    show("shared model evidence, dot, shorter literal inside", """
        SELECT count(*),sum(contains(eo,'. ')),sum(contains(eo,'. ') AND
        (contains(substr(upper(eo),length(origin_port)+1),origin_port||' FOR '||destination_port) OR
         contains(substr(upper(eo),length(origin_port)+1),origin_port||' TO '||destination_port)))
        FROM r WHERE mo AND md AND eo=ed""")
    show("source,n,model,structured,other,located,exact", """SELECT source,count(*),sum(mo AND md),
           sum(structured),sum(NOT mo AND NOT md AND NOT structured),sum(located),sum(has_exact_coords)
           FROM r GROUP BY source ORDER BY 2 DESC,1""")
    show("precision", """SELECT record_kind,coord_precision,count(*),sum(has_exact_coords)
                         FROM r GROUP BY ALL ORDER BY 3 DESC,1""")
    show("orphan endpoints", """SELECT count(*) FROM ends e ANTI JOIN p ON e.pid=p.port_id
                                WHERE ok AND pid IS NOT NULL""")
    show("intermediate", """SELECT count(*),sum(ok),sum(eo LIKE 'source:%' OR ed LIKE 'source:%'),
           sum(origin_port IS NULL OR destination_port IS NULL) FROM j WHERE intermediate_ports IS NOT NULL""")
    show("aliases", """SELECT count(*) FILTER(starts_with(meth,'homonym_')),
        count(distinct rid) FILTER(starts_with(meth,'homonym_')),count(*) FILTER(meth='port_complex_alias'),
        count(distinct rid) FILTER(meth='port_complex_alias'),count(*) FILTER(meth='fixed_id') FROM ends WHERE ok""")
    show("gn_2637986 north, south, bare", """SELECT sum(label='NORTH SHIELDS'),
         sum(label='SOUTH SHIELDS'),sum(label='SHIELDS') FROM ends WHERE ok AND pid='gn_2637986'""")
    show("one missing NMHR, WIID", """SELECT source,count(distinct rid) FROM ends WHERE pid IS NULL
         AND other IS NOT NULL AND ((source='NMHR' AND label='SHIELDS') OR
         (source='WIID' AND label IN ('WICKLOW','WEXFORD','NEWRY'))) GROUP BY source ORDER BY 1""")
    show("dock endpoints, rows, non-UK endpoints, non-UK rows", r"""
        SELECT count(*),count(distinct rid),sum(country<>'United Kingdom'),
               count(distinct rid) FILTER(country<>'United Kingdom')
        FROM ends JOIN p ON pid=port_id WHERE ok AND source='NMHR' AND regexp_matches(label,' DOCKS?$')""")
    db.execute(r"""
        CREATE VIEW checked AS
        SELECT e.rid,e.source,e.side,e.ok,e.conf,e.pid,u.cc,u.admin1,t.admin1 AS wanted
        FROM ends e JOIN meta u ON e.pid=u.port_id JOIN regions t
          ON u.cc=t.cc AND upper(trim(split_part(hint,',',2)))=upper(t.ascii)
        WHERE meth='fixed_id' AND u.cc IN ('AU','CA','US','GB');
        CREATE VIEW flagged AS
        SELECT h.rid,h.side,min(km(p.lat,p.lon,c.lat,c.lon)) AS nearest
        FROM checked h JOIN p ON h.pid=p.port_id JOIN cities c ON c.cc=h.cc AND c.admin1=h.wanted
        WHERE h.ok AND h.admin1<>h.wanted GROUP BY h.rid,h.side;
        CREATE VIEW matches AS
        WITH names AS (
          SELECT *, trim(regexp_replace(regexp_replace(regexp_replace(upper(name),'\(.*$',''),
          '^(?:S[. ]*S|HMS|MV|SV|RMS|THE|S/V|M/V|F/V|FV|STEAMER)\.? +',''),'[^A-Z0-9]','','g')) nm,
          coalesce(year_sunk,try_cast(regexp_extract(narrative,'^([12][0-9]{3})\b',1) AS integer)) yr FROM r)
        SELECT a.rid id1,b.rid id2,a.source<>b.source AS different,
          a.origin_id=b.origin_id AND a.destination_id=b.destination_id AS agree,
          a.origin_id=b.destination_id AND a.destination_id=b.origin_id AS reverse_od,
          CASE WHEN a.located AND b.located THEN km(a.lat,a.lon,b.lat,b.lon) END AS d
        FROM names a JOIN names b USING(nm,yr) WHERE a.rid<b.rid AND length(a.nm)>=4
          AND a.nm NOT IN ('UNKNOWN','UNIDENTIFIED','UNNAMED','NONAME');
    """)
    show("fixed", """SELECT count(*),sum(ok),count(distinct rid) FILTER(ok),sum(admin1<>wanted),
         sum(ok AND admin1<>wanted),min(conf) FILTER(ok AND admin1<>wanted),
         count(distinct (rid,side)) FILTER(ok) FROM checked""")
    show("fixed by source", """SELECT source,count(*),count(distinct rid),sum(admin1<>wanted)
         FROM checked WHERE ok GROUP BY source ORDER BY 1""")
    show("far", "SELECT count(*),sum(nearest>1000) FROM flagged")
    show("pairs", """SELECT different,count(*),sum(agree),sum(reverse_od) FROM matches
                     WHERE d<=25 GROUP BY different ORDER BY 1""")
    show("reverse pairs", "SELECT id1,id2,round(d) FROM matches WHERE reverse_od ORDER BY 1,2")
    flags = defaultdict(set)
    inspect_text(db, flags)

    def ids(sql):
        return {row[0] for row in db.sql(sql).fetchall()}

    flags["admin"] = ids("SELECT rid FROM checked WHERE ok AND admin1<>wanted")
    flags["dock"] = ids(r"""SELECT rid FROM ends JOIN p ON pid=port_id WHERE ok AND source='NMHR'
                      AND regexp_matches(label,' DOCKS?$') AND country<>'United Kingdom'""")
    flags["via_structured"] = ids("SELECT rid FROM r WHERE structured AND intermediate_ports IS NOT NULL")
    flags["itinerary"] = flags["via_after"] | flags["via_label"] | flags["last_from"]
    flags["roles"] = set().union(*(v for k, v in flags.items() if k.startswith("role_")))
    flags["review"] = flags["roles"] | flags["admin"] | flags["dock"] | flags["reverse_text"] | flags["alternative"]
    high = ids("SELECT rid FROM r WHERE high")
    located = ids("SELECT rid FROM r WHERE located")
    routes = ids("SELECT rid FROM r")
    via = ids("SELECT rid FROM r WHERE intermediate_ports IS NOT NULL")
    for label, group in sorted(flags.items()):
        limit = None if args.ids and label not in ("explicit", "roles", "review", "itinerary") else 3
        print(label, "n", len(group), "high", len(group & high), "located", len(group & located),
              "via", len(group & via), "rid", sorted(group)[:limit])
    print("outside review", len(routes - flags["review"]), "located", len(located - flags["review"]))
    recover(db, args.ids)
    db.close()
    if hashes != inputs():
        raise RuntimeError("Inputs changed during the audit")


if __name__ == "__main__":
    main()
