# Local hybrid paragraph ranking

After importing books, click **Index paragraphs · MiniLM** or send `/indexbooks`. This is optional and synchronous: the dashboard can be busy for several minutes on large libraries. Rerun after imports; already indexed paragraphs are skipped. No server or keys required. Each 384-dimensional float vector takes 1536 bytes plus SQLite overhead. Removing a book removes its embeddings. Queries scan vectors in batches scoped to the session and optional book.

Use `/readbooks [book number] question` for the ranked extractive reader, `/readbooks81` to compare the previous reader. Without the optional index, `/readbooks` falls back to v81. Local tools also tries the hybrid reader for otherwise unanswered WH questions with content-word overlap, after other tools, local references and existing library replies. This fallback is not the benchmark path. Returned quotes show provenance, not a guarantee of support. One unrelated shared word can produce a wrong answer.

## Setup

Follow [v20](../v0.20/README.md) and [v41](../v0.41/README.md) for MobileBERT and MiniLM attribution and requirements. Tested on Linux x86-64, Python 3.11, NumPy <2:

```
python -m pip install 'numpy<2' tokenizers==0.21.4 tflite-runtime==2.14.0 onnxruntime==1.20.1
python fetch20.py
python -c 'import semantic41; semantic41.fetch()'
```

The new tree model ships with Grove; encoder and reader weights are separate. Conceptual reference: [hybrid search notebook](https://github.com/dotaiz/AI-ML/blob/71bf943b42402a5e7ea659c981e857d83d924e99/demo_applications/simple-rag/HybridSearch.ipynb). No hosted generation, web search or external workflow code used.

## Measurements

Same [SciQ CSV, source credit, deduplication and seed 79](../v0.79/README.md). Retrieve from the entire shuffled support library (10,473 distinct texts). No answer options or labels passed to inference. Pilot first 300, 272 with references: first exact reference hits 191 BM25, 123 MiniLM, 164 reciprocal rank fusion; reject naive blend. See `../v0.92/pilot.json`.

Train on first 2,000 questions including pilot. Combine 24 BM25 and 24 nearest embedding results. Label by exact paragraph equality. Retain 1,739 groups with a matching paragraph among candidates (67,414 pairs); use 28 rank, similarity, length, phrase and window overlap features including differences from group maxima. Export 120 depth-limited trees to NumPy. No answer labels or question identifiers in features.

Next 300 questions excluding repeated nonempty reference targets from training or earlier test cases. Same underlying book is visible throughout, including as negative candidates. Previously used collection, not independent science testing. Top one and top three compare reconstructed paragraphs before/after reranking on 275 supported questions. End-to-end compares v81 with the hybrid reader on all 300, **including** 25 without supplied references. This also changes chunk reconstruction. 186→191 normalized exact (13 fixes/8 losses); 212→220 quote substrings in reference; 159→162 both. The small answer gain does not establish generalization. Different datasets and slices should not be pooled with earlier scores.

Fetch `/tmp/sci79` as in v79. Use a fresh benchmark folder. The first call builds a reusable database. Training needs scikit-learn 1.6.1, not needed to query.

```
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
d=$(mktemp -d)
python compare92.py /tmp/sci79 "$d" 0 300
python train93.py /tmp/sci79 "$d/bench.db"
python compare93.py /tmp/sci79 "$d/bench.db" 300
```

`frozen.sha256` predates the optional book argument; `patch -s -o /tmp/old93.py rank93.py < releases/v0.93/rank.patch` reconstructs the exact original ranker. `current.sha256` covers deployment.

The v94 deployment updates library93.py. To reconstruct its v93 checksum use `patch -s -o /tmp/library93-original.py library93.py < releases/v0.93/library.patch`.
