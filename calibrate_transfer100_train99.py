"""Train/validation-only calibration for semantic answer transfer.

A deterministic question-hash holdout is removed from both the NQ pack and its
precomputed MiniLM index before fitting a fresh Select65 tree model. Validation
answers come only from the NQ training pack. This supports threshold selection
without consuming any benchmark dev/test answers. Keep artifacts outside Git.
"""
import argparse
import hashlib
import json
import random
import shutil
import sqlite3
import tempfile
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import numpy as np
import dense28
import dense64
import packs08
import select65
import train65
import transfer100
from train06 import normalize


def heldout(key, modulus=10, bucket=0):
    if modulus < 2 or not 0 <= bucket < modulus:
        raise ValueError("invalid holdout modulus or bucket")
    return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:4], "big") % modulus == bucket


def prepare(source_db, source_index, outdir, modulus=10, bucket=0):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    db_path, index_path = outdir / "nq_train_only.db", outdir / "nq_train_only.npz"
    with sqlite3.connect(source_db) as source, sqlite3.connect(db_path) as target:
        source.backup(target)
        rows = target.execute("SELECT s FROM facts WHERE pack='nq'").fetchall()
        keys = sorted({r[0] for r in rows})
        val_keys = {key for key in keys if heldout(key, modulus, bucket)}
        if not val_keys or len(val_keys) == len(keys):
            raise ValueError("empty train/validation partition")
        target.executemany("DELETE FROM facts WHERE pack='nq' AND s=?", ((k,) for k in val_keys))
        old = target.execute("SELECT sha256 FROM packs WHERE name='nq'").fetchone()[0]
        split_digest = hashlib.sha256((old + f"/{modulus}/{bucket}/train").encode()).hexdigest()
        retained_count = target.execute("SELECT count(*) FROM facts WHERE pack='nq'").fetchone()[0]
        target.execute("UPDATE packs SET sha256=?,rows=? WHERE name='nq'", (split_digest, retained_count))
        target.commit()

    with np.load(source_index, allow_pickle=False) as data:
        source_keys, matrix = data["keys"], data["matrix"]
    keep = np.array([key.decode() not in val_keys for key in source_keys], dtype=bool)
    retained_keys, retained_matrix = source_keys[keep], matrix[keep]
    with index_path.open("wb") as stream:
        np.savez(stream, sha=split_digest, keys=retained_keys, matrix=retained_matrix)
    return db_path, index_path, val_keys, split_digest


def train_model(db_path, index_path, model_path, sample_size=8192, seed=65):
    with packs08.connect(db_path) as db:
        with patch("dense64.INDEX", index_path), patch("select65.MODEL", model_path):
            dense28.load.cache_clear()
            select65.load.cache_clear()
            result = train65.run(db, sample_size=sample_size, seed=seed)
    dense28.load.cache_clear()
    select65.load.cache_clear()
    return result


def validation_rows(source_db, val_keys, count=1500, seed=9901):
    with packs08.connect(source_db) as db:
        grouped = defaultdict(set)
        for row in db.execute("SELECT s,subject,value FROM facts WHERE pack='nq'"):
            if row["s"] in val_keys:
                grouped[row["s"]].add(row["value"])
    rows = [(q, sorted(values)) for q, values in grouped.items()
            if values and 10 <= len(q) <= 200 and q.startswith(("who ", "what ", "where ", "when ", "which ", "how many ", "how much ", "in what ", "in which "))]
    random.Random(seed).shuffle(rows)
    return rows[:count]


def evaluate(db_path, index_path, model_path, rows):
    import select65 as selector
    old_index, old_model, old_search = dense64.INDEX, selector.MODEL, dense64.search
    dense64.INDEX, selector.MODEL = index_path, model_path
    dense64.search = lambda db, vector: old_search(db, vector, index_path)
    dense28.load.cache_clear()
    selector.load.cache_clear()
    thresholds = (-4, -2, -1, 0, 0.5, 1, 1.5, 2, 3, 4)
    report = {str(t): {"returned": 0, "exact": 0} for t in thresholds}
    try:
        with packs08.connect(db_path) as db:
            for q, refs in rows:
                hit = transfer100.pick(db, q)
                if not hit:
                    continue
                for threshold in thresholds:
                    if hit[2] >= threshold:
                        bucket = report[str(threshold)]
                        bucket["returned"] += 1
                        bucket["exact"] += normalize(hit[0]) in {normalize(x) for x in refs}
    finally:
        dense64.INDEX, selector.MODEL, dense64.search = old_index, old_model, old_search
        dense28.load.cache_clear()
        selector.load.cache_clear()
    for values in report.values():
        values["precision"] = values["exact"] / values["returned"] if values["returned"] else None
        values["coverage"] = values["returned"] / len(rows) if rows else None
    return {"queries": len(rows), "thresholds": report}


def run(db_path, source_index, outdir, sample_size=8192, val_count=1500, modulus=10, bucket=0):
    db_path, source_index, outdir = map(Path, (db_path, source_index, outdir))
    train_db, train_index, val_keys, digest = prepare(db_path, source_index, outdir, modulus, bucket)
    model_path = outdir / "select65_train_partition.npz"
    train_report = train_model(train_db, train_index, model_path, sample_size)
    rows = validation_rows(db_path, val_keys, val_count)
    val_report = evaluate(train_db, train_index, model_path, rows)
    model_hash = hashlib.sha256(model_path.read_bytes()).hexdigest()
    with packs08.connect(db_path) as source:
        source_hash = source.execute("SELECT sha256 FROM packs WHERE name='nq'").fetchone()[0]
    return {
        "source_nq_pack_sha256": source_hash,
        "candidate_bank_partition_sha256": digest,
        "holdout": f"sha256(normalized question) modulo {modulus} == {bucket}",
        "heldout_distinct_questions": len(val_keys),
        "selector_training": train_report,
        "validation": val_report,
        "selector_sha256": model_hash,
        "warning": "Validation uses NQ training labels only. Thresholds are for development; select one before a new, untouched evaluation and never tune on NQ dev/test answers.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("preview-packs.db"))
    parser.add_argument("--index", type=Path, default=dense64.INDEX)
    parser.add_argument("--outdir", type=Path, required=True, help="Temporary output directory outside Git")
    parser.add_argument("--sample-size", type=int, default=8192)
    parser.add_argument("--validation-count", type=int, default=1500)
    parser.add_argument("--modulus", type=int, default=10)
    parser.add_argument("--bucket", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(run(args.db, args.index, args.outdir, args.sample_size,
                         args.validation_count, args.modulus, args.bucket), indent=2))
