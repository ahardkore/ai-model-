"""Freeze two independent geographical tables. No network access at runtime."""

import json, gzip, csv, sys, hashlib, re
from pathlib import Path
import zipfile, travel99, geo32
from geonamescache import GeonamesCache
from importlib.metadata import version

DEST = Path(__file__).parent / "releases/v0.99-travel"


def save(name, data):
    payload = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode()
    with (DEST / name).open("wb") as f, gzip.GzipFile(
        filename="", fileobj=f, mode="wb", mtime=0
    ) as z:
        z.write(payload)


def build(path):
    if (
        version("geonamescache") != "3.0.0"
        or hashlib.sha256(path.read_bytes()).hexdigest()
        != "d8a9cee539e81664fd926483579c010b4d0f861da198e9b13f66f2938a931f89"
    ):
        raise ValueError("Unexpected travel inputs")
    db = GeonamesCache(min_city_population=500)
    cities = [
        [
            r[k]
            for k in (
                "name",
                "countrycode",
                "admin1code",
                "latitude",
                "longitude",
                "timezone",
                "geonameid",
            )
        ]
        for r in db.get_cities().values()
    ]
    shards = [[] for _ in range(128)]
    for row in cities:
        shards[travel99.bucket(geo32.key(row[0]))].append(row)
    with zipfile.ZipFile(DEST / "cities.zip", "w") as z:
        for i, rows in enumerate(shards):
            z.writestr(
                zipfile.ZipInfo(str(i)),
                json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(),
                compress_type=zipfile.ZIP_DEFLATED,
            )
    save("states.json.gz", {k: v["name"] for k, v in db.get_us_states().items()})
    ports = {}
    with path.open(encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            code = r["iata_code"]
            if r["type"] == "closed" or not re.fullmatch("[A-Z]{3}", code):
                continue
            if code in ports:
                raise ValueError(code)
            ports[code] = [
                r["name"],
                r["municipality"],
                r["iso_country"],
                float(r["latitude_deg"]),
                float(r["longitude_deg"]),
                r["icao_code"],
                r["scheduled_service"] == "yes",
                r["type"],
            ]
    save("airports.json.gz", ports)
    print(len(cities), len(ports), len(set(p[2] for p in ports.values())))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
