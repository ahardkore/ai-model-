"""Build an optional SQLite FTS index from Wikipedia JSONL, XML, or Parquet.

Supported sources include json-wikipedia JSONL, current-revision MediaWiki XML,
and Answer.AI enwiki article Parquet shards. The builder indexes passages and
preserves article/revision attribution; it does not train on or ingest QA pairs.
"""

import bz2
import gzip
import html
import json
import re
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
import zipfile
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


def _codex_records(path):
    """Stream the English Wikipedia excerpts bundled with the CoDEx GitHub repo."""
    path = Path(path)
    data = path / "data" if (path / "data").is_dir() else path
    entities_path = data / "entities" / "en" / "entities.json"
    extracts_path = data / "entities" / "en" / "extracts.zip"
    if not entities_path.is_file() or not extracts_path.is_file():
        raise ValueError("Expected CoDEx files data/entities/en/{entities.json,extracts.zip}")
    with entities_path.open(encoding="utf-8") as stream:
        entities = json.load(stream)
    with zipfile.ZipFile(extracts_path) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.endswith(".txt"):
                continue
            qid = Path(member.filename).stem
            entity = entities.get(qid, {})
            title = _clean(entity.get("label") or qid)
            url = str(entity.get("wiki") or "").strip()
            if not title or not url.startswith("https://en.wikipedia.org/"):
                continue
            try:
                text = archive.read(member).decode("utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            source = f"Wikipedia contributors · CC BY-SA 4.0 / GFDL · {url} · CoDEx English extract (snapshot circa 2020; no revision ID supplied)"
            for paragraph in re.split(r"\n\s*\n", text):
                for body in chunks(paragraph):
                    yield title, body, source


def _answerdotai_records(path):
    """Stream Answer.AI enwiki article Parquet shards into cited passages.

    The dataset's article rows contain complete Markdown in ``md`` and exact
    revision IDs. It intentionally reads article rows rather than chunk rows,
    so passage boundaries remain independently controlled by Grove.
    """
    try:
        import pyarrow.dataset as ds
    except ImportError as exc:
        raise RuntimeError("Install pyarrow to index Wikipedia Parquet files") from exc

    path = Path(path)
    dataset = ds.dataset(str(path), format="parquet", exclude_invalid_files=True)
    required = {"title", "revision_id", "md"}
    missing = required - set(dataset.schema.names)
    if missing:
        raise ValueError(f"Parquet dataset missing required columns: {', '.join(sorted(missing))}")
    columns = ["title", "revision_id", "md"]
    if "timestamp" in dataset.schema.names:
        columns.append("timestamp")
    scanner = dataset.scanner(columns=columns, batch_size=32, use_threads=True)
    for batch in scanner.to_batches():
        for row in batch.to_pylist():
            title = _clean(row.get("title"))
            revision_id = str(row.get("revision_id") or "").strip()
            markdown = str(row.get("md") or "")
            if not title or not revision_id or not markdown:
                continue
            timestamp = str(row.get("timestamp") or "unknown")
            revision_url = "https://en.wikipedia.org/w/index.php?oldid=" + quote(revision_id, safe="")
            source = f"{SOURCE} · {revision_url} · revision timestamp {timestamp} · transformed by Answer.AI wiki2dataset"
            # Preserve section headings as lightweight context on each passage.
            heading = ""
            for paragraph in re.split(r"\n\s*\n", markdown):
                paragraph = paragraph.strip()
                if not paragraph:
                    continue
                if paragraph.startswith("#"):
                    heading = _clean(paragraph.lstrip("# "))
                    continue
                contextual = f"{heading}: {paragraph}" if heading else paragraph
                for body in chunks(contextual):
                    yield title, body, source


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
    if not source_file.is_file() and not source_file.is_dir():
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
            if source_file.is_dir() and any(
                (source_file / relative).is_file()
                for relative in ("data/entities/en/extracts.zip", "entities/en/extracts.zip")
            ):
                source_records = _codex_records(source_file)
            elif source_file.is_dir() or source_file.suffix == ".parquet":
                source_records = _answerdotai_records(source_file)
            elif source_file.name.endswith((".xml", ".xml.bz2")):
                source_records = _xml_records(source_file)
            else:
                source_records = records(source_file)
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
    stop = {"what", "who", "where", "when", "which", "why", "how", "is", "are", "was", "were", "the", "a", "an", "of", "in", "to", "for", "and", "or", "on", "with", "does", "do", "did", "s", "t", "re", "ve"}
    terms = list(dict.fromkeys(term for term in terms if term not in stop))
    if not terms:
        return []
    quoted = ['"' + term.replace('"', '""') + '"' for term in terms]
    match_any = " OR ".join(quoted)
    match_all = " AND ".join(quoted)
    with closing(sqlite3.connect(path)) as db:
        # Exact co-occurrence is a high-precision signal for long, specific
        # questions; retain broad OR results as a recall-oriented fallback.
        strict = []
        if len(terms) >= 2:
            strict = db.execute(
                "SELECT title,body,source FROM passages WHERE passages MATCH ? ORDER BY bm25(passages,1.5,1,0) LIMIT ?",
                (match_all, limit),
            ).fetchall()
        broad = db.execute(
            "SELECT title,body,source FROM passages WHERE passages MATCH ? ORDER BY bm25(passages,1.5,1,0) LIMIT ?",
            (match_any, limit),
        ).fetchall()
    merged = list(dict.fromkeys(strict + broad))
    return merged[:limit]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="JSONL, MediaWiki XML, one Parquet file, or a directory of Parquet shards")
    parser.add_argument("--output", type=Path, default=INDEX)
    parser.add_argument("--minimum-passages", type=int, default=1000)
    args = parser.parse_args()
    print(build(args.source, args.output, args.minimum_passages))
