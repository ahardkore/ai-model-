"""Report semantic train/dev question overlap candidates without reading answers.

This is an audit aid, not a duplicate labeler: high embedding similarity needs
manual review and may reflect common question wording rather than leakage.
"""

import argparse
import hashlib
import json
import random
from pathlib import Path

import numpy as np

import dense28
import dense64
import semantic41
from lora99 import cases
from train06 import normalize


def run(dev_path, nq_data, index=None, batch_size=32, max_queries=100, seed=812):
    dev_path, nq_data = Path(dev_path), Path(nq_data)
    index = Path(index) if index else dense64.INDEX
    if not index.is_file():
        raise FileNotFoundError(index)
    questions = []
    with dev_path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                q = json.loads(line).get("question", "").strip()
                if q:
                    questions.append(q)
    train_questions = {normalize(q) for q, _ in cases(nq_data, True)}
    digest, keys, matrix = dense28.load(index, index.stat().st_mtime_ns)
    matrix = np.asarray(matrix)
    normalized_keys = [normalize(k.decode() if isinstance(k, bytes) else str(k)) for k in keys]
    exact_set = train_questions | set(normalized_keys)
    exact = [normalize(q) in exact_set for q in questions]
    thresholds = (0.80, 0.85, 0.90, 0.95)
    nearest_scores, nearest_questions = [], []
    nonexact = [q for q, is_exact in zip(questions, exact) if not is_exact]
    if max_queries is not None and max_queries > 0 and len(nonexact) > max_queries:
        random.Random(seed).shuffle(nonexact)
        nonexact = nonexact[:max_queries]
    candidates = nonexact
    for start in range(0, len(candidates), batch_size):
        batch = candidates[start : start + batch_size]
        vectors = semantic41.embed(batch)
        sims = matrix @ vectors.T
        for col, q in enumerate(batch):
            # Exclude normalized exact matches even if index and pack contain a
            # duplicate under different internal keys.
            sims_col = sims[:, col].copy()
            for i, key in enumerate(normalized_keys):
                if key == normalize(q):
                    sims_col[i] = -np.inf
            i = int(sims_col.argmax())
            nearest_scores.append(float(sims_col[i]))
            nearest_questions.append((q, keys[i].decode() if isinstance(keys[i], bytes) else str(keys[i])))
    values = np.asarray(nearest_scores, dtype=float)
    with index.open("rb") as stream:
        index_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "dataset": "NQ-Open original dev question-overlap audit",
        "dense_index_sha256": index_sha,
        "dev_records": len(questions),
        "exact_normalized_train_question_overlaps": sum(exact),
        "nonexact_dev_questions": len(nonexact),
        "nonexact_questions_scanned_for_embedding": len(candidates),
        "embedding_sample_seed": seed,
        "nearest_question_embedding_cosine_quantiles": {
            str(p): round(float(np.quantile(values, p)), 4) for p in (0.5, 0.9, 0.95, 0.99)
        } if len(values) else {},
        "nonexact_nearest_neighbor_counts_by_cosine": {
            str(t): int((values >= t).sum()) for t in thresholds
        },
        "highest_similarity_pairs_for_manual_review": [
            {"dev_question": q, "train_question": train_q, "cosine": round(score, 4)}
            for score, (q, train_q) in sorted(zip(nearest_scores, nearest_questions), reverse=True)[:20]
        ],
        "warning": "Cosine similarity is only a candidate signal, not proof of leakage. No NQ dev answers were loaded. Manually review high-similarity pairs before excluding anything or changing a score.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path, help="NQ-open.dev.jsonl")
    parser.add_argument("--nq-data", type=Path, required=True, help="NQ training pack folder")
    parser.add_argument("--index", type=Path, default=dense64.INDEX)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--max-queries", type=int, default=100, help="sample this many non-exact dev questions for embedding audit; 0 scans all")
    parser.add_argument("--seed", type=int, default=812)
    args = parser.parse_args()
    print(json.dumps(run(args.dev, args.nq_data, args.index, args.batch_size,
                         args.max_queries, args.seed), indent=2, ensure_ascii=False))
