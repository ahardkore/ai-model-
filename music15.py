"""Offline Hot 100 performer lookup. Never infer a songwriter from an artist."""

from pathlib import Path
import re, sqlite3
from contextlib import closing
from facts14 import clean

INDEX = Path(__file__).resolve().parent / "music15.db"


def lookup(q, path=INDEX):
    if not path.is_file():
        return None
    m = re.fullmatch(
        r"who (?:sang|sings|sung|performs|performed|is the singer of|is the artist of) (.+)",
        clean(q),
    )
    if not m:
        return None
    name = m[1]
    if name.startswith(("originally ", "first ", "the original ")):
        return None
    with closing(sqlite3.connect(path)) as db:
        for key in dict.fromkeys(
            [name, re.sub(r"^(?:the )?song (?:called )?", "", name)]
        ):
            rows = db.execute(
                "select artist,song,peak,weeks,first from tracks where key=? order by peak,weeks desc,first",
                (key,),
            ).fetchall()
            if not rows:
                continue
            artist, song, peak, weeks, first = rows[0]
            if len(rows) > 1 and rows[1][2] == peak and rows[1][3] == weeks:
                return None
            return (
                artist,
                f"Hot 100 · {song} · peak #{peak} · first charted {first}"
                + (
                    " · highest-charting of multiple recordings"
                    if len(rows) > 1
                    else ""
                ),
            )
