"""Stream json-wikipedia JSONL records into an optional SQLite FTS index.

The upstream converter emits one Wikipedia Article record per JSON line. This
builder indexes only main-namespace English article paragraphs and preserves
article/history attribution. It does not ingest article templates or QA pairs.
"""

import bz2
import gzip
import html
import json
import re
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

INDEX = Path(__file__).with_name("wikipedia99.db")
SOURCE = "Wikipedia contributors · CC BY-SA 4.0 / GFDL"
MAX_CHARS = 1800


def _open(path):
    path = Path(path)
    return gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open(encoding="utf-8")


def _clean(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]{1,200}>", " ", text)
    text = re.sub(r"\{\{[^{}]{0,500}\}\}", " ", text)
    return " ".join(text.split())


def chunks(text, limit=MAX_CHARS):
    """Split long article paragraphs at whitespace, avoiding giant FTS passages."""
    text = _clean(text)
    if not text or text.startswith(("thumb|", "citation needed", "coordinates|", "template[", "{{")):
        return
    while len(text) > limit:
        cut = text.rfind(" ", 0, limit + 1)
        if cut < limit // 2:
            cut = limit
        part, text = text[:cut].strip(), text[cut:].strip()
        if len(part) >= 40:
            yield part
    if len(text) >= 40:
        yield text


def article_records(record):
    """Yield title, passage and attribution from one converter JSON article."""
    if not isinstance(record, dict):
        return
    if record.get("lang") not in ("en", "EN"):
        return
    if record.get("type") not in ("ARTICLE", "MAIN"):
        return
    if record.get("redirect"):
        return
    if record.get("integerNamespace", 0) != 0 or record.get("namespace", ""):
        return
    title = _clean(record.get("title"))
    wiki_title = str(record.get("wikiTitle") or "").strip()
    if not title or not wiki_title:
        return
    history_url = "https://en.wikipedia.org/w/index.php?title=" + quote(wiki_title, safe="_") + "&action=history"
    timestamp = str(record.get("timestamp") or "unknown dump revision")
    source = f"{SOURCE} · {history_url} · page timestamp {timestamp}"
    for paragraph in record.get("paragraphs") or ():
        for body in chunks(paragraph):
            yield title, body, source


def records(path):
    with _open(path) as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            # Deduplicate repeated paragraphs within this article only, keeping
            # memory bounded regardless of the number of dump pages.
            seen = set()
            for item in article_records(row):
                identity = item[:2]
                if identity not in seen:
                    seen.add(identity)
                    yield item


def _xml_records(path):
    """Stream current-page XML dumps (including concatenated bzip2 streams)."""
    try:
        import mwparserfromhell
    except ImportError as exc:
        raise RuntimeError("Install mwparserfromhell to index a Wikipedia XML dump") from exc
    path = Path(path)
    stream = bz2.open(path, "rb") if path.name.endswith(".bz2") else path.open("rb")

    def local(element, name):
        return next((child for child in element if child.tag.rsplit("}", 1)[-1] == name), None)

    with stream:
        root = None
        for event, element in ET.iterparse(stream, events=("start", "end")):
            name = element.tag.rsplit("}", 1)[-1]
            if root is None and event == "start":
                root = element
            if event != "end" or name != "page":
                continue
            title_node, ns_node, redirect_node = (local(element, name) for name in ("title", "ns", "redirect"))
            title = title_node.text if title_node is not None else ""
            namespace = ns_node.text if ns_node is not None else ""
            if title and namespace == "0" and redirect_node is None:
                revisions = [child for child in element if child.tag.rsplit("}", 1)[-1] == "revision"]
                if revisions:
                    revision = revisions[-1]
                    revision_id = local(revision, "id")
                    timestamp = local(revision, "timestamp")
                    text_node = local(revision, "text")
                    raw = text_node.text if text_node is not None else ""
                    if raw and revision_id is not None:
                        parsed = mwparserfromhell.parse(raw)
                        if any("disambiguation" in str(template.name).casefold() for template in parsed.filter_templates()):
                            element.clear()
                            if root is not None:
                                root.clear()
                            continue
                        plain = parsed.strip_code(normalize=True, collapse=False)
                        history = f"https://en.wikipedia.org/w/index.php?oldid={quote(revision_id.text or '')}"
                        source = f"{SOURCE} · {history} · revision timestamp {timestamp.text if timestamp is not None else 'unknown'}"
                        for paragraph in re.split(r"\n\s*\n", plain):
                            for body in chunks(paragraph):
                                yield " ".join(title.split()), body, source
            element.clear()
            if root is not None:
                root.clear()


def build(source_file, path=INDEX, minimum_passages=1):
    """Atomically build from converter JSONL or a standard Wikipedia XML dump."""
    source_file, path = Path(source_file), Path(path)
    if not source_file.is_file():
        raise FileNotFoundError(source_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        target = Path(folder) / "wikipedia.db"
        with closing(sqlite3.connect(target)) as db, db:
            db.execute(
                "CREATE VIRTUAL TABLE passages USING fts5(title,body,source UNINDEXED,tokenize='porter unicode61')"
            )
            db.execute("CREATE TABLE article_titles(title TEXT PRIMARY KEY) WITHOUT ROWID")
            batch = []
            passage_count = article_count = 0
            title_batch = []
            source_records = _xml_records(source_file) if source_file.name.endswith((".xml", ".xml.bz2")) else records(source_file)
            for title, body, source in source_records:
                batch.append((title, body, source))
                title_batch.append((title,))
                passage_count += 1
                if len(batch) >= 2000:
                    db.executemany("INSERT INTO passages VALUES(?,?,?)", batch)
                    db.executemany("INSERT OR IGNORE INTO article_titles VALUES(?)", title_batch)
                    batch.clear()
                    title_batch.clear()
            if batch:
                db.executemany("INSERT INTO passages VALUES(?,?,?)", batch)
                db.executemany("INSERT OR IGNORE INTO article_titles VALUES(?)", title_batch)
            article_count = db.execute("SELECT count(*) FROM article_titles").fetchone()[0]
            db.execute("DROP TABLE article_titles")
            if passage_count < minimum_passages:
                raise ValueError(f"Too few English article passages: {passage_count}")
            db.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT) WITHOUT ROWID")
            db.executemany(
                "INSERT INTO metadata VALUES(?,?)",
                [
                    ("source", SOURCE),
                    ("source_file", source_file.name),
                    ("source_size_bytes", str(source_file.stat().st_size)),
                    ("source_mtime_ns", str(source_file.stat().st_mtime_ns)),
                    ("articles", str(article_count)),
                    ("passages", str(passage_count)),
                ],
            )
            db.execute("INSERT INTO passages(passages) VALUES('optimize')")
        target.replace(path)
    return passage_count, article_count


def shortlist(question, path=INDEX, limit=5):
    """FTS candidate search in the same tuple format used by Grove's readers."""
    if not Path(path).is_file() or not question.strip():
        return []
    terms = re.findall(r"[\w]+", question.casefold())
    stop = {"what", "who", "where", "when", "which", "why", "how", "is", "are", "was", "were", "the", "a", "an", "of", "in", "to", "for", "and", "or", "on", "with", "does", "do", "did"}
    terms = [term for term in terms if term not in stop]
    if not terms:
        return []
    match = " OR ".join('"' + term.replace('"', '""') + '"' for term in dict.fromkeys(terms))
    with closing(sqlite3.connect(path)) as db:
        return db.execute(
            "SELECT title,body,source FROM passages WHERE passages MATCH ? ORDER BY bm25(passages,1.5,1,0) LIMIT ?",
            (match, limit),
        ).fetchall()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("json_dump", type=Path, help="json-wikipedia newline-delimited JSON, optionally .gz")
    parser.add_argument("--output", type=Path, default=INDEX)
    parser.add_argument("--minimum-passages", type=int, default=1000)
    args = parser.parse_args()
    print(build(args.json_dump, args.output, args.minimum_passages))
