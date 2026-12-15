"""Seal human review samples without scores, catalogue keys or model outputs."""

import json
import os
import subprocess
from pathlib import Path

import duckdb
import pandas as pd

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import key, TEXT, INT, FLOAT
from pipeline.phase1b.queues import OBS, ROOT

FOLDER = Path("research/review_1b")
SCORES = ROOT / "scores.parquet"
LABELS = [k for k in TEXT if k != "evidence"] + INT + FLOAT + ["intermediate_ports"]


def encode(records):
    return b"".join(
        (
            json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
        ).encode()
        for x in records
    )


def seal(path, body):
    if path.exists():
        if path.is_symlink() or path.read_bytes() != body:
            raise ValueError("Refusing to replace a sealed packet")
    else:
        atomic(path, body)


def texts(obs):
    dev = set(Path("pipeline/tests/development_hashes.txt").read_text().splitlines())
    q = obs.dropna(subset=["narrative"]).sort_index().copy()
    q["digest"] = q.narrative.map(key)
    q = q[~q.digest.isin(dev)].drop_duplicates("digest")
    q["band"] = pd.cut(
        q.narrative.str.len(), [0, 79, 219, 699, float("inf")], labels=False
    )
    q["rank"] = q.digest.map(lambda x: key("text-1b/" + x))
    q["stratum"] = q.source + "-" + q.band.astype(str)
    q = q.sort_values("rank")
    q["population"] = q.groupby("stratum").digest.transform("size")
    return q.groupby("stratum").head(12).copy()


def pairs():
    # Sample from the entire blocked population, before adjudication and official joins.
    with duckdb.connect(config={"threads": 2, "memory_limit": "2GB"}) as db:
        return db.execute(
            """
        WITH strata AS (
            SELECT unique_id_l, unique_id_r, round(metres) AS separation,
              concat(
               CASE WHEN match_probability < .10 THEN 'low'
                    WHEN match_probability < .55 THEN 'mid'
                    WHEN match_probability < .95 THEN 'review' ELSE 'high' END,
               CASE WHEN metres < 100 THEN '-near' WHEN metres <= 500 THEN '-local' ELSE '-far' END,
               CASE WHEN named THEN '-named' ELSE '-sparse' END,
               CASE WHEN src_l IN ('AWOIS','ENC') OR src_r IN ('AWOIS','ENC') THEN '-US'
                    WHEN src_l IN ('WIID','HED','NMRW') OR src_r IN ('WIID','HED','NMRW') THEN '-UKIE'
                    WHEN src_l IN ('AUCHD','WAM','NZ_LINZ') OR src_r IN ('AUCHD','WAM','NZ_LINZ') THEN '-ANZ'
                    ELSE '-OTHER' END) AS stratum,
              sha256('pair-1b/' || unique_id_l || '|' || unique_id_r) AS hash_id
            FROM read_parquet(?)
        )
        SELECT *, count(*) OVER (PARTITION BY stratum) AS population
        FROM strata
        QUALIFY row_number() OVER (PARTITION BY stratum ORDER BY hash_id) <= 12
        ORDER BY hash_id
        """,
            [str(SCORES)],
        ).df()


def generate(obs, label):
    if label == "texts":
        frame = texts(obs)
        for rid, r in frame.iterrows():
            yield dict(sample_id=r["rank"], narrative=r.narrative), [rid], r
    elif label == "pairs":
        frame = pairs()
        attrs = [
            "name",
            "year_sunk",
            "depth_m",
            "ship_type",
            "coord_precision",
            "narrative",
        ]

        def side(rid):
            return json.loads(obs.loc[rid, attrs].to_json(force_ascii=False))

        for _, r in frame.iterrows():
            a, b = r.unique_id_l, r.unique_id_r
            if int(r.hash_id[-1], 16) % 2:
                a, b = b, a
            yield (
                dict(
                    sample_id=r.hash_id,
                    metres=int(r.separation),
                    left=side(a),
                    right=side(b),
                ),
                [a, b],
                r,
            )
    else:
        raise ValueError("Task")


def build():
    os.umask(0o077)
    base = FOLDER / "local"
    subprocess.run(["git", "check-ignore", "-q", str(base / "probe")], check=True)
    obs = pd.read_parquet(OBS).set_index("rid")
    if not obs.index.is_unique:
        raise ValueError("Duplicate catalogue key")
    manifest = dict(
        observations=sha(OBS), scores=sha(SCORES), status="pending_human_review"
    )
    for label, fields in [("texts", LABELS), ("pairs", ["match"])]:
        body, index, templates = [], [], []
        for row, keys, meta in generate(obs, label):
            body.append(row)
            index.append(
                dict(
                    sample_id=row["sample_id"],
                    rids=keys,
                    stratum=meta.stratum,
                    population=int(meta.population),
                )
            )
        if len(index) < 500 or len(set(r["sample_id"] for r in index)) != len(index):
            raise ValueError("Sample too small or duplicate ID")
        packet = encode(body)
        digest = key(packet.decode())
        path = base / digest[:12]
        path.mkdir(parents=True, exist_ok=True)
        seal(path / (label + ".jsonl"), packet)
        seal(ROOT / (label + "-" + digest[:12] + "-review-map.jsonl"), encode(index))
        for row in body:
            templates.append(
                dict(
                    sample_id=row["sample_id"],
                    packet_sha256=digest,
                    reviewer="",
                    review_type="human",
                    status="unread",
                    comment="",
                    **{f: None for f in fields},
                )
            )
        seal(path / "template.jsonl", encode(templates))
        manifest[label] = dict(
            rows=len(index),
            sha256=digest,
            strata=len(set(r["stratum"] for r in index)),
            template=sha(path / "template.jsonl"),
            fields=fields,
        )
    atomic(
        FOLDER / "manifest.json",
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode(),
    )
    print({k: manifest[k]["rows"] for k in ("texts", "pairs")})


if __name__ == "__main__":
    build()
