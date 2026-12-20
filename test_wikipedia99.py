import bz2
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import wikipedia99


class WikipediaIndex(unittest.TestCase):
    def test_only_english_main_articles_and_bounded_clean_paragraphs(self):
        article = {
            "title": "Example Article", "wikiTitle": "Example_Article", "wid": 42,
            "lang": "en", "namespace": "", "integerNamespace": 0,
            "timestamp": "2024-01-02T03:04:05Z", "type": "ARTICLE",
            "paragraphs": ["A useful paragraph with &amp; decoded text that is long enough for the index."],
        }
        self.assertEqual(len(list(wikipedia99.article_records(article))), 1)
        self.assertIn("decoded text", list(wikipedia99.article_records(article))[0][1])
        for bad in [
            dict(article, lang="it"), dict(article, type="CATEGORY"),
            dict(article, integerNamespace=1), dict(article, redirect="Target"),
        ]:
            self.assertEqual(list(wikipedia99.article_records(bad)), [])
        long_parts = list(wikipedia99.chunks("word " * 1000, limit=100))
        self.assertEqual(list(wikipedia99.chunks("TEMPLATE[DEFAULTSORT:Example]")), [])
        self.assertGreater(len(long_parts), 1)
        self.assertTrue(all(len(part) <= 100 for part in long_parts))

    def test_build_and_search_jsonl(self):
        article = {
            "title": "Example Article", "wikiTitle": "Example_Article", "wid": 42,
            "lang": "en", "namespace": "", "integerNamespace": 0,
            "timestamp": "2024-01-02T03:04:05Z", "type": "ARTICLE",
            "paragraphs": ["The amber lighthouse protects ships from dangerous coastal rocks."],
        }
        with tempfile.TemporaryDirectory() as folder:
            source, index = Path(folder) / "articles.jsonl", Path(folder) / "wiki.db"
            source.write_text(json.dumps(article) + "\n", encoding="utf-8")
            self.assertEqual(wikipedia99.build(source, index), (1, 1))
            hits = wikipedia99.shortlist("What protects ships from coastal rocks?", index)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0][0], "Example Article")
            self.assertIn("CC BY-SA 4.0", hits[0][2])
            self.assertIn("action=history", hits[0][2])
            with sqlite3.connect(index) as db:
                meta = dict(db.execute("SELECT key,value FROM metadata"))
            self.assertEqual(meta["articles"], "1")
            self.assertEqual(meta["passages"], "1")

    def test_shortlist_prefers_exact_term_cooccurrence_but_keeps_or_fallback(self):
        target = {
            "title": "Douglas Adams", "wikiTitle": "Douglas_Adams", "lang": "en",
            "namespace": "", "integerNamespace": 0, "type": "ARTICLE",
            "paragraphs": ["Douglas Adams wrote The Hitchhiker's Guide to the Galaxy, a science fiction comedy series."],
        }
        distractor = {
            "title": "Science fiction comedy", "wikiTitle": "Science_fiction_comedy", "lang": "en",
            "namespace": "", "integerNamespace": 0, "type": "ARTICLE",
            "paragraphs": ["The Hitchhiker's Guide to the Galaxy is a science fiction comedy. The Guide and Galaxy are famous; this entry has no author."],
        }
        with tempfile.TemporaryDirectory() as folder:
            source, index = Path(folder) / "articles.jsonl", Path(folder) / "wiki.db"
            source.write_text("\n".join(json.dumps(x) for x in (distractor, target)), encoding="utf-8")
            wikipedia99.build(source, index)
            hits = wikipedia99.shortlist("Who wrote The Hitchhiker's Guide to the Galaxy?", index)
            self.assertEqual(hits[0][0], "Douglas Adams")
            # A query with no exact all-term match still gets broad candidates.
            fallback = wikipedia99.shortlist("Who directed Galaxy?", index)
            self.assertTrue(fallback)

    def test_build_and_search_codex_github_corpus(self):
        import zipfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "codex"
            archive_dir = root / "data/entities/en"
            archive_dir.mkdir(parents=True)
            (archive_dir / "entities.json").write_text(json.dumps({
                "Q42": {"label": "Douglas Adams", "wiki": "https://en.wikipedia.org/wiki/Douglas_Adams"}
            }), encoding="utf-8")
            with zipfile.ZipFile(archive_dir / "extracts.zip", "w") as archive:
                archive.writestr("extracts/Q42.txt", "Douglas Adams wrote The Hitchhiker's Guide to the Galaxy and was a British author.")
            index = Path(folder) / "wiki.db"
            self.assertEqual(wikipedia99.build(root, index), (1, 1))
            hits = wikipedia99.shortlist("Who wrote Hitchhiker's Guide?", index)
            self.assertEqual(hits[0][0], "Douglas Adams")
            self.assertIn("CC BY-SA", hits[0][2])
            self.assertIn("Douglas_Adams", hits[0][2])
            self.assertIn("no revision ID supplied", hits[0][2])
            from evaluate_wikipedia99 import evaluate
            metrics = evaluate(root, index, limit=1, seed=1, k=5)
            self.assertEqual(metrics["queries"], 1)
            self.assertEqual(metrics["hybrid_recall_at_k"], 1.0)

    def test_build_and_search_answerdotai_parquet(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("pyarrow is optional")
        with tempfile.TemporaryDirectory() as folder:
            source, index = Path(folder) / "articles.parquet", Path(folder) / "wiki.db"
            pq.write_table(pa.table({
                "title": ["Example Article"],
                "revision_id": ["987654"],
                "timestamp": ["2026-09-01T00:00:00Z"],
                "md": ["# Coastal safety\n\nThe amber lighthouse protects ships from dangerous coastal rocks."],
            }), source)
            self.assertEqual(wikipedia99.build(source, index), (1, 1))
            hits = wikipedia99.shortlist("What protects ships from coastal rocks?", index)
            self.assertEqual(hits[0][0], "Example Article")
            self.assertIn("oldid=987654", hits[0][2])
            self.assertIn("Coastal safety", hits[0][1])
            self.assertIn("Answer.AI wiki2dataset", hits[0][2])

    def test_streams_bz2_mediawiki_xml_and_uses_revision_citation(self):
        xml = b'''<?xml version="1.0" encoding="UTF-8"?>
        <mediawiki xmlns="http://www.mediawiki.org/xml/export-0.10/">
          <page><title>Example Article</title><ns>0</ns><id>42</id><revision>
            <id>1001</id><timestamp>2025-03-04T05:06:07Z</timestamp>
            <text xml:space="preserve">The [[Library of Congress]] stores rare books.

It serves researchers from around the world with reading rooms and public research programs.</text>
          </revision></page>
          <page><title>Category:Test</title><ns>14</ns><id>43</id><revision><id>1002</id><text>ignored namespace</text></revision></page>
          <page><title>Redirect</title><ns>0</ns><id>44</id><redirect title="Example Article" /></page>
          <page><title>Ambiguous</title><ns>0</ns><id>45</id><revision><id>1003</id><timestamp>2025-03-04T05:06:07Z</timestamp><text>{{disambiguation}}</text></revision></page>
        </mediawiki>'''
        with tempfile.TemporaryDirectory() as folder:
            source, index = Path(folder) / "enwiki.xml.bz2", Path(folder) / "wiki.db"
            split = xml.index(b"<page>") + 24
            # A multistream-style file is a concatenation of bzip2 members.
            source.write_bytes(bz2.compress(xml[:split]) + bz2.compress(xml[split:]))
            self.assertEqual(wikipedia99.build(source, index), (2, 1))
            hits = wikipedia99.shortlist("Which library stores rare books?", index)
            self.assertEqual(hits[0][0], "Example Article")
            self.assertIn("oldid=1001", hits[0][2])

    def test_too_small_build_preserves_previous_index(self):
        with tempfile.TemporaryDirectory() as folder:
            source, index = Path(folder) / "articles.jsonl", Path(folder) / "wiki.db"
            source.write_text("{}\n", encoding="utf-8")
            index.write_bytes(b"old index")
            with self.assertRaises(ValueError):
                wikipedia99.build(source, index, minimum_passages=1)
            self.assertEqual(index.read_bytes(), b"old index")


if __name__ == "__main__":
    unittest.main()
