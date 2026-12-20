"""Index GeoNames time zones near airport municipalities, separately from the airport table."""

import json, zipfile
from collections import defaultdict
import numpy as np
from sklearn.neighbors import BallTree
import travel99 as t, geo32
from build_travel99 import save


def build():
    by_country = defaultdict(list)
    with zipfile.ZipFile(t.ROOT / "cities.zip") as z:
        for shard in z.namelist():
            for row in json.loads(z.read(shard)):
                c = t.City(*row)
                if c.zone:
                    by_country[c.country].append(c)
    ports = defaultdict(list)
    for p in t.airports()[0].values():
        if p.municipality:
            ports[p.country].append(p)
    matches = {}
    for code, group in ports.items():
        places = by_country.get(code)
        if not places:
            continue
        tree = BallTree(
            np.radians([[c.lat, c.lon] for c in places]), metric="haversine"
        )
        dist, ids = tree.query(
            np.radians([[p.lat, p.lon] for p in group]), k=min(3, len(places))
        )
        for p, ds, ix in zip(group, dist, ids):
            if ds[0] * 6371 > 50 or len({places[i].zone for i in ix}) != 1:
                continue
            c = places[ix[0]]
            matches[p.code] = [c.zone, c.ident]
    save("zones.json.gz", matches)
    print(len(matches))


if __name__ == "__main__":
    build()
