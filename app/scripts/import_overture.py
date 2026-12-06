"""Add real Boston places from an Overture Maps download to the catalog.

  pip install overturemaps pyarrow
  overturemaps download --bbox=-71.19,42.22,-70.98,42.40 \\
      -f geoparquet --type=place -o boston.geoparquet
  python app/scripts/import_overture.py boston.geoparquet --release 2026-11-18.0

Overture's places theme is published under CDLA-Permissive-2.0 (some rows Apache-2.0 or CC0), so
it may be used in a product and for training. It has names, coordinates and categories but no
opening hours, and its categories are noisy: many "historic sites" are apartment buildings, and the
"museum" categories include shops and a second "Museum of Science" at the wrong address. So only
outdoor places are imported (parks, squares, monuments, burying grounds, beaches, piers). They are
free, and assumed open 06:00-22:00; the entry says so and is marked unverified. Museums, cafes and
restaurants stay hand-checked (or come later with live hours).

The hand-checked places in the catalog are kept as they are. Running the script again replaces
every imported place (ids start with "ov-") and leaves the rest alone.
"""

import argparse
import json
import re
import struct
import sys
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "data" / "boston_places.json"
BBOX = {"west": -71.16, "south": 42.32, "east": -71.03, "north": 42.39}  # the walkable core
OUTDOOR_HOURS = ("06:00", "22:00")
CURATED_RADIUS = 250  # metres: a hand-checked place already covers anything this close

# Overture category -> (interest tag, minutes on site, what we call it)
KINDS = {
    "park": ("nature", 30, "Park"),
    "memorial_park": ("history", 20, "Memorial park"),
    "nature_reserve": ("nature", 45, "Nature reserve"),
    "botanical_garden": ("nature", 45, "Botanical garden"),
    "beach": ("nature", 30, "Beach"),
    "pier": ("views", 20, "Pier"),
    "public_plaza": ("architecture", 15, "Square or plaza"),
    "monument": ("history", 10, "Monument or memorial"),
    "sculpture_statue": ("art", 10, "Statue or sculpture"),
    "cemetery": ("history", 25, "Burying ground"),
    "fort": ("history", 30, "Fort"),
    "lighthouse": ("views", 15, "Lighthouse"),
}
MIN_CONFIDENCE = 0.85
MIN_DATASETS = {"park": 3}  # parks listed by only two sources are mostly pocket lots
# Business-like or junk names that carry a place category in the source data.
JUNK = re.compile(
    r"\b(apartments?|llc|inc|co\.|group|engraving|gravestones?|realty|construction|dealer|"
    r"paintings?|shop|store|salon|cruise|rowing|association|lofts?|towers?|residences?|parking|"
    r"playgrounds?|fields?|courts?|rink)\b",
    re.I,
)
SKIP_NAMES = {"the alchemist", "zerto", "studs"}
NAME_OK = re.compile(r"^[A-Za-z0-9À-ÿ'’.&,()/ -]{4,60}$")


def normalize(name):
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\bthe\b", "", name.lower())).strip()


def metres(a, b):
    """Rough distance in metres between (lat, lng) pairs; fine at city scale."""
    dy = (a[0] - b[0]) * 111_000
    dx = (a[1] - b[1]) * 111_000 * 0.74
    return (dx * dx + dy * dy) ** 0.5


def entry(row, kind):
    """One catalog place from a source row (id, name, lat, lng, locality, datasets)."""
    tag_kind = KINDS[kind]
    place = {
        "id": "ov-" + row["id"][:12],
        "name": row["name"].strip(),
        "area": row.get("locality") or "Boston",
        "lat": round(row["lat"], 5),
        "lng": round(row["lng"], 5),
        "tags": [tag_kind[0]],
        "visit_minutes": tag_kind[1],
        "cost_per_person": 0,
        "description": f"{tag_kind[2]} in {row.get('locality') or 'Boston'}.",
        "verified": [],
        "overture_id": row["id"],
        "open": OUTDOOR_HOURS[0],
        "close": OUTDOOR_HOURS[1],
        "note": "Outdoor place with no posted hours; 06:00-22:00 is an assumption.",
    }
    return place


def duplicate(row, key, seen):
    """Same place as one already taken: a near name match, or the same name anywhere close by."""
    metres_apart = metres((row["lat"], row["lng"]), seen[:2])
    same = seen[2] == key
    return (metres_apart < 300 and (same or seen[2] in key or key in seen[2])) or (
        same and metres_apart < 1500
    )


def select(rows, curated):
    """Pick the rows worth importing, as catalog entries, best-known first."""
    taken = [(p["lat"], p["lng"], normalize(p["name"])) for p in curated]
    pins = [(p["lat"], p["lng"]) for p in curated]
    curated_names = {normalize(p["name"]) for p in curated}
    out = []
    for row in sorted(rows, key=lambda r: -r["confidence"] * r["datasets"]):
        kind, name = row["category"], row["name"] or ""
        if kind not in KINDS or row["status"] != "open" or row["confidence"] < MIN_CONFIDENCE:
            continue
        inside = BBOX["south"] <= row["lat"] <= BBOX["north"]
        inside = inside and BBOX["west"] <= row["lng"] <= BBOX["east"]
        if not inside or row["datasets"] < MIN_DATASETS.get(kind, 1):
            continue
        if not NAME_OK.match(name) or JUNK.search(name) or name.lower() in SKIP_NAMES:
            continue
        key = normalize(name)
        beside_curated = any(metres((row["lat"], row["lng"]), pin) < CURATED_RADIUS for pin in pins)
        named_like_curated = any(c in key or key in c for c in curated_names)
        if beside_curated or named_like_curated or any(duplicate(row, key, t) for t in taken):
            continue
        taken.append((row["lat"], row["lng"], key))
        out.append(entry(row, kind))
    return out


def read_rows(path):
    import pyarrow.parquet as pq

    columns = ["id", "geometry", "confidence", "names", "taxonomy", "operating_status"]
    table = pq.read_table(path, columns=columns + ["addresses", "sources"])
    for r in table.to_pylist():
        lng, lat = struct.unpack("<dd", r["geometry"][5:21])  # WKB point, little endian
        taxonomy, names = r["taxonomy"] or {}, r["names"] or {}
        addresses = r["addresses"] or [{}]
        yield {
            "id": r["id"],
            "name": names.get("primary"),
            "category": taxonomy.get("primary"),
            "status": r["operating_status"],
            "confidence": r["confidence"] or 0,
            "lat": lat,
            "lng": lng,
            "locality": (addresses[0] or {}).get("locality"),
            "datasets": len({s.get("dataset") for s in r["sources"] or []}),
        }


def merge(catalog, imported, release):
    kept = [p for p in catalog["places"] if "overture_id" not in p]
    catalog["places"] = kept + imported
    catalog["overture_release"] = release
    return catalog


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("geoparquet")
    parser.add_argument("--release", required=True, help="Overture release, e.g. 2026-11-18.0")
    parser.add_argument("--catalog", default=str(CATALOG))
    args = parser.parse_args(argv)
    path = Path(args.catalog)
    catalog = json.loads(path.read_text())
    curated = [p for p in catalog["places"] if "overture_id" not in p]
    imported = select(read_rows(args.geoparquet), curated)
    path.write_text(json.dumps(merge(catalog, imported, args.release), indent=1) + "\n")
    print(f"imported {len(imported)} places next to {len(curated)} hand-checked ones")
    return 0


if __name__ == "__main__":
    sys.exit(main())
