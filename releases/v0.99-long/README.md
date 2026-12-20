# Reading long pasted documents

In Read & learn, paste a document with blank lines between paragraphs and ask a question with the Evidence reader. Alternatively send `Passage: …` followed by a newline and `Question: …` under that profile. Existing 32,768-character body and 400-character question limits apply. See [reader dependencies and dataset](../v0.99-adapt/README.md). No book import, NQ examples or generator required.

For passages over 1,500 characters, rank sections with the local MS MARCO cross-encoder. Read up to three with MobileBERT and Grove-Adapt, then select by relevance plus 0.4 times the span logit. Section numbers count the nonempty chunks after splitting, not pages. Paragraphs above 1,350 characters use overlapping chunks. The original path still handles missing reranker, over 64 sections or no winning extract. For pre-change evidence_chat99.py apply evidence.patch with patch -p0 in a disposable copy.

## Paired test

SQuAD 1.1 dev (Rajpurkar et al., Wikipedia contributors, CC BY-SA 4.0), using the hash-checked data in [foundation](../v0.99-foundation/README.md). Use `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 python validate_long99.py /tmp/dev100 605 100 12`. Offsets in the disjoint target paragraph sampler from validate_adapt99; five prior pilot cases skipped. Each question gets up to 12 contiguous paragraphs from its article, varying target position cyclically subject to article boundaries. Other paragraphs can recur. The target is always present. The old score uses the previous pasted-passage selector; the new score uses Assistant.ask, fresh sessions, Local tools. No credit for metadata. Source means the displayed quotation occurs in the target paragraph. Token F1 sums are over all questions. Timing was under varying CPU contention, not a speed benchmark.

paired.json: 80 → 89 exact (12 fixes, 3 losses), 84.65 → 93.01 token F1 percent. All 100 returned verbatim extracts. 97 target quotes, 88 joint. This is a custom answerable subset, not full SQuAD, blind testing, or general knowledge accuracy. Questions needing synthesis across paragraphs and missing answers remain limitations.

Replication: change arguments to `/tmp/dev100 705 100 8` for the next 100 targets and up to eight paragraphs. confirm.json: 79 → 84 exact (9 fixes, 4 losses), 84.78 → 89.58 F1 percent, 97 target quotes, 84 joint. Combined 159 → 173/200 exact, 84.71 → 91.30 F1 percent, 194 target quotes, 172 joint. The windows differ in length, so this pooled score describes this specific mix. The separate [open-domain experiment](../v0.99-blend/README.md) was rejected.
