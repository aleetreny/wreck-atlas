"""Verify link metadata only. Reuse rights on images and meshes are independent."""

from collections import Counter
import json
import re
import time
from urllib.parse import unquote, urlparse
import concurrent.futures

import pandas as pd
import requests
from pipeline.acquire import atomic, sha
from pipeline.cloud.language import key, ROOT
from pipeline.phase1b.queues import OBS

CACHE = ROOT.parent.parent / "raw" / "media_v2"
METADATA = ROOT / "external_media.parquet"


def get(url, stem, *, image=False, params=None):
    if urlparse(url).hostname not in {
        "commons.wikimedia.org",
        "api.sketchfab.com",
        "gsi.geodata.gov.ie",
    } or not url.startswith("https://"):
        raise ValueError("Host")
    path = CACHE / (stem + ".json")
    if path.is_file():
        old = json.loads(path.read_bytes())
        if old["status"] != 429 or time.time() - path.stat().st_mtime < max(
            1800, old.get("delay", 0)
        ):
            return old
        atomic(path.with_suffix(".429"), path.read_bytes())
    out = {
        "url": url,
        "status": 0,
        "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    for attempt in range(3):
        if attempt:
            time.sleep(2**attempt)
        try:
            with requests.get(
                url,
                params=params,
                headers={
                    "User-Agent": "WreckAtlas/1.0 (public catalogue link checks for Alejandro Treny)"
                },
                stream=True,
                allow_redirects=False,
                timeout=(10, 25),
            ) as r:
                out["status"] = r.status_code
                if r.status_code == 429:
                    delay = r.headers.get("Retry-After", "")
                    out["delay"] = int(delay) if delay.isdigit() else 3600
                if r.status_code in (502, 503, 504):
                    continue
                if r.status_code == 200:
                    out["mime"] = r.headers.get("Content-Type", "")
                    if image:
                        b = next(r.iter_content(128), b"")
                        out["valid"] = out["mime"].lower().startswith(
                            "image/"
                        ) and b.startswith((b"\xff\xd8\xff", b"\x89PNG", b"GIF8"))
                    elif "json" in out["mime"]:
                        out["metadata"] = r.json()
                break
        except (requests.RequestException, ValueError):
            continue
    atomic(path, json.dumps(out, sort_keys=True).encode())
    return out


def sketchfab():
    uid = "infomar"
    url = f"https://api.sketchfab.com/v3/models?user={uid}"
    models = {}
    for i in range(80):
        if not url:
            break
        if not url.startswith("https://api.sketchfab.com/v3/models?"):
            raise ValueError("Redirect")
        r = get(url, "models-" + str(i))
        if r["status"] != 200:
            break
        data = r["metadata"]
        for m in data["results"]:
            if m["user"]["username"].lower() == uid:
                models[m["uid"]] = m
        url = data["next"]
        time.sleep(0.45)
    return models


def commons(urls):
    base = "https://commons.wikimedia.org/w/api.php"
    by = {}
    names = {
        u: "File:" + unquote(u.split("FilePath/")[1]).replace("_", " ") for u in urls
    }
    for i in range(0, len(urls), 25):
        chunk = urls[i : i + 25]
        params = dict(
            action="query",
            format="json",
            formatversion=2,
            prop="imageinfo",
            iiprop="url|extmetadata|mime",
            iiextmetadatafilter="LicenseShortName|LicenseUrl|AttributionRequired",
            titles="|".join(names[u] for u in chunk),
        )
        stem = "commons-" + key(params["titles"])
        if not (CACHE / (stem + ".json")).exists():
            time.sleep(10)
        r = get(base, stem, params=params)
        if r["status"] in (401, 403, 429) or "metadata" not in r:
            break
        q = r["metadata"].get("query", {})
        cleaned = {n["from"]: n["to"] for n in q.get("normalized", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for u in chunk:
            nm = names[u]
            page = pages.get(cleaned.get(nm, nm), {})
            if not page.get("imageinfo"):
                continue
            f = page["imageinfo"][0]
            meta = f.get("extmetadata", {})
            if f.get("mime", "").startswith("image/"):
                by[u] = {
                    "source_url": f.get("descriptionurl"),
                    "license": meta.get("LicenseShortName", {}).get("value"),
                    "license_url": meta.get("LicenseUrl", {}).get("value"),
                }
        time.sleep(0.5)
    return by


def gallery(url):
    return get(url, "gsi-" + key(url), image=True)


def noaa():
    """Credit each NOAA mesh separately. Prefer direct primary-source embeds."""
    from pipeline.abyss import models
    from pipeline.acquire import RAW

    registry = models()
    d = pd.read_parquet(OBS, columns=["name", "source_url", "source", "rid"])
    subset = d[d.source.eq("NOAA_ONMS")]
    by_url = subset.set_index("source_url").rid.to_dict()
    links = {}
    for f in sorted(
        (CACHE.parent / "extra_na/noaa_onms_pd/pages/monitor").glob("*.html")
    ):
        meta = json.loads(f.with_suffix(".html.meta.json").read_bytes())
        rid = by_url.get(meta["url"]) or by_url.get(meta["final_url"])
        if not rid:
            continue
        if sha(f) != meta["sha256"] or meta["http_status"] != 200:
            raise ValueError("NOAA page provenance")
        body = f.read_text()
        for uid in registry.id:
            if uid in body:
                if uid in links and links[uid][0] != rid:
                    raise ValueError("Ambiguous primary embed")
                links[uid] = (rid, "official_embed")
    # Only accept an exact, unique vessel title inside the corresponding NOAA collection.
    d = subset[subset.rid.str.startswith("NOAA_ONMS:html:mallows_potomac/")]
    unique = d[~d.name.str.upper().duplicated(False)]
    titles = dict(zip(unique.name.str.upper(), unique.rid, strict=True))
    for f in sorted((RAW / "collections").glob("*.json")):
        for m in json.loads(f.read_bytes())["results"]:
            uid = m["uid"]
            rid = titles.get(m["name"].upper())
            if (
                rid
                and uid not in links
                and re.search(r"\b(?:Mallows|Potomac)\b", m["description"], re.I)
            ):
                links[uid] = (rid, "official_collection_exact_title")
    for m in registry.itertuples():
        if m.id in links:
            rid, method = links[m.id]
            yield dict(
                rid=rid,
                kind="model",
                url=m.source_url,
                verified=True,
                source_url=m.source_url,
                license=m.license,
                license_url=m.license_url,
                asset_id=m.id,
                attribution=m.creator,
                publisher=m.publisher,
                method=m.method,
                association=method,
            )


def collect():
    df = pd.read_parquet(OBS, columns=["source", "rid", "photo_url", "model_url"])
    urls = sorted(set(df[df.source.eq("INFOMAR")].photo_url.dropna()))
    wd = sorted(set(df[df.source.eq("WD")].photo_url.dropna()))
    models = sketchfab()
    ids = set(df.model_url.dropna().str.extract("([a-f0-9]{32})")[0].dropna())
    for identifier in sorted(ids - models.keys()):
        link = "https://api.sketchfab.com/v3/models/" + identifier
        r = get(link, "item-" + identifier)
        if r["status"] in (401, 403, 429):
            break
        entry = r.get("metadata", {})
        if entry.get("uid") == identifier:
            models[identifier] = entry
        time.sleep(0.6)
    print("Models", len(models), flush=True)
    metadata = commons(wd)
    print("Images with metadata", len(metadata), flush=True)
    gsi = {}
    for i in range(0, len(urls), 16):
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            gsi.update(
                zip(urls[i : i + 16], pool.map(gallery, urls[i : i + 16]), strict=True)
            )
        if any(r["status"] in (401, 403, 429) for r in gsi.values()):
            break
        time.sleep(0.25)
    print(Counter(r["status"] for r in gsi.values()))
    rows = []
    for r in df[df.photo_url.notna() | df.model_url.notna()].itertuples():
        if pd.notna(r.photo_url):
            url = r.photo_url.replace("http://commons.", "https://commons.")
            valid = r.photo_url in metadata or gsi.get(url, {}).get("valid", False)
            additional = metadata.get(
                r.photo_url, dict(source_url=url, license=None, license_url=None)
            )
            rows.append(
                dict(rid=r.rid, kind="image", url=url, verified=valid, **additional)
            )
        if pd.notna(r.model_url):
            uid = re.search(r"[a-f0-9]{32}", r.model_url)
            m = models.get(uid[0], {}) if uid else {}
            lic = m.get("license") or {}
            rows.append(
                dict(
                    rid=r.rid,
                    kind="model",
                    url=r.model_url,
                    verified=bool(m),
                    source_url=m.get("viewerUrl", r.model_url),
                    license=lic.get("label"),
                    license_url=lic.get("url"),
                )
            )
    data = pd.DataFrame(rows + list(noaa()))
    data["association"] = data.association.fillna("source_link")
    data["link_only"] = True
    data["asset_terms_known"] = data.license.notna()
    data["asset_credit_required"] = True
    data.to_parquet(METADATA, index=False, compression="zstd")
    manifest = dict(
        observations=sha(OBS),
        files={p.name: sha(p) for p in sorted(CACHE.glob("*.json"))},
        output=sha(METADATA),
    )
    atomic(ROOT / "media.json", json.dumps(manifest, sort_keys=True, indent=2).encode())
    print(data.groupby(["kind", "verified"]).size())


if __name__ == "__main__":
    collect()
