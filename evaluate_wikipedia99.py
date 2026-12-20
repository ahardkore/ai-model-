"""Run a deterministic lexical-retrieval diagnostic on the CoDEx extracts.

This measures whether article snippets retrieve their own source article. It is
not a QA benchmark: no answer generation, PopQA examples, training, or tuning.
"""

import argparse
import json
import random
import re
import sqlite3
import zipfile
from pathlib import Path

import wikipedia99

STOP = set(
    "a an the and are as at be been before between but by can did do does for from had has have he her his in into is it its may more most not of on or our she that their them there these they this those to was were what when where which who will with would".split()
)


def evaluate(codex_root, index=wikipedia99.INDEX, limit=500, seed=7701, k=5):
    """Compare OR-only baseline with current AND-first/OR-fallback FTS retrieval."""
    root, index = Path(codex_root), Path(index)
    metadata_path = root / "data/entities/en/entities.json"
    archive_path = root / "data/entities/en/extracts.zip"
    if not metadata_path.is_file() or not archive_path.is_file():
        raise FileNotFoundError("Expected CoDEx data/entities/en/{entities.json,extracts.zip}")
    if not index.is_file():
        raise FileNotFoundError(index)
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    rng = random.Random(seed)
    with zipfile.ZipFile(archive_path) as archive, sqlite3.connect(index) as db:
        members = [
            item for item in archive.infolist()
            if not item.is_dir() and item.filename.endswith(".txt")
        ]
        rng.shuffle(members)
        metrics = {"or": {"hits": 0, "rr": 0.0}, "hybrid": {"hits": 0, "rr": 0.0}}
        tested = 0
        for item in members:
            entity = metadata.get(Path(item.filename).stem, {})
            title = " ".join(str(entity.get("label") or "").split())
            if not title:
                continue
            text = archive.read(item).decode("utf-8", "ignore")
            title_terms = set(re.findall(r"[\w]+", title.casefold()))
            terms = []
            for term in re.findall(r"[\w]+", text.casefold()):
                if len(term) > 2 and term not in STOP and term not in title_terms and term not in terms:
                    terms.append(term)
                    if len(terms) == 3:
                        break
            if len(terms) < 3:
                continue

            quoted = ['"' + term.replace('"', '""') + '"' for term in terms]
            any_query = " OR ".join(quoted)
            rows = db.execute(
                "SELECT title FROM passages WHERE passages MATCH ? "
                "ORDER BY bm25(passages,1.5,1,0) LIMIT ?",
                (any_query, k),
            ).fetchall()
            baseline = [row[0] for row in rows]
            question = "What is " + " ".join(terms) + "?"
            hybrid = [row[0] for row in wikipedia99.shortlist(question, index, k)]
            tested += 1
            for key, ranked in (("or", baseline), ("hybrid", hybrid)):
                positions = [i + 1 for i, candidate in enumerate(ranked) if candidate.casefold() == title.casefold()]
                if positions:
                    metrics[key]["hits"] += 1
                    metrics[key]["rr"] += 1.0 / positions[0]
            if tested >= limit:
                break

    if not tested:
        raise ValueError("No usable CoDEx extracts found")
    return {
        "queries": tested,
        "top_k": k,
        "seed": seed,
        "probe": "first three distinct non-stopword body terms, excluding title terms",
        "or_only_recall_at_k": round(metrics["or"]["hits"] / tested, 4),
        "hybrid_recall_at_k": round(metrics["hybrid"]["hits"] / tested, 4),
        "or_only_mrr": round(metrics["or"]["rr"] / tested, 4),
        "hybrid_mrr": round(metrics["hybrid"]["rr"] / tested, 4),
        "limitation": "source-conditioned lexical retrieval diagnostic, not QA accuracy or an independent benchmark",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codex_root", type=Path)
    parser.add_argument("--index", type=Path, default=wikipedia99.INDEX)
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--seed", type=int, default=7701)
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.codex_root, args.index, args.limit, args.seed, args.k), indent=2))


if __name__ == "__main__":
    main()
