"""Download pinned chart data only; build the offline lookup atomically."""

from pathlib import Path
import json, hashlib, sqlite3, subprocess, tempfile, sys
from contextlib import closing
from music15 import INDEX, clean

URL = "https://api.github.com/repos/mhollingshead/billboard-hot-100/contents/all.json?ref=c3f9c0e900daf806245c573bdbb653b2445c78d7"
SHA = "e472af2d073189649b1a9f6b7a5061c926abf9ca2f93ac9cb80a55b9674f8710"


def build(source, target=INDEX):
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Chart checksum mismatch")
    weeks = json.loads(data)
    tracks = {}
    for week in weeks:
        for row in week["data"]:
            song, artist = row["song"], row["artist"]
            key = (clean(song), clean(artist))
            t = tracks.setdefault(key, [key[0], artist, song, 101, 0, week["date"]])
            t[3] = min(t[3], row["this_week"])
            t[4] += 1
            t[5] = min(t[5], week["date"])
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        path = Path(folder) / "music.db"
        with closing(sqlite3.connect(path)) as db:
            db.execute("create table tracks(key,artist,song,peak,weeks,first)")
            db.executemany("insert into tracks values(?,?,?,?,?,?)", tracks.values())
            db.execute("create index by_title on tracks(key)")
            db.commit()
        path.replace(target)
    print(len(tracks), len(weeks), weeks[0]["date"], weeks[-1]["date"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        if len(sys.argv) > 1:
            path = Path(sys.argv[1])
        else:
            path = Path(folder) / "chart.json"
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    URL,
                    "-o",
                    str(path),
                ],
                check=True,
            timeout=900,
            )
        build(path)
