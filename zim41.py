"""Read Kiwix-compatible archives without serving or rendering HTML."""

from html.parser import HTMLParser
from pathlib import Path
import os, re


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def search(path, q):
    from libzim.reader import Archive
    from libzim.search import Query, Searcher

    archive = Archive(str(path))
    paths = []
    if archive.has_entry_by_title(q):
        paths.append(archive.get_entry_by_title(q).path)
    if archive.has_fulltext_index:
        searcher = Searcher(archive)
        hits = searcher.search(Query().set_query(q))
        paths.extend(hits.getResults(0, 5))
    rows = []
    for key in dict.fromkeys(paths):
        entry = archive.get_entry_by_path(key)
        item = entry.get_item()
        if not item.mimetype.startswith("text/html"):
            continue
        parser = Text()
        parser.feed(bytes(item.content[:2000000]).decode("utf8", "replace"))
        body = " ".join(" ".join(parser.parts).split())
        if body:
            match = re.search(re.escape(q), body, re.I)
            start = max(0, match.start() - 100) if match else 0
            rows.append((entry.title, body[start : start + 650]))
    return rows


def respond(q):
    path = Path(os.getenv("GROVE_ZIM", "models/library.zim"))
    if not path.is_file():
        return "Set GROVE_ZIM to your offline .zim file before starting Grove."
    try:
        rows = search(path, q)
    except ImportError:
        return "Install libzim per releases/v0.41/README.md."
    except (RuntimeError, ValueError, OSError, KeyError):
        return "Could not read the archive or query."
    return (
        "\n\n".join(f"{path.name} · {title}\n{body}" for title, body in rows[:2])
        or "No matching articles. For unindexed archives use the exact title."
    )
