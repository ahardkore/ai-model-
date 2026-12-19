# v0.5 · experimental passage readers

These are small reading specialists, not an upgrade to general chat. The earlier `reading_lab.py` experiment is separate. No library, conversation history, or assistant tools contributed to model-only scores.

|Native model|Bytes|Practice before → after /64|Training anchors /80|Held-out /64|Transfer /12|
|---|---:|---:|---:|---:|---:|
|Pocket|61,263|11 → 46|57 → 68|18 → 14|0|
|Reader|194,887|12 → 32|28 → 43|10 → 9|0|

`passage05.py` generates 640 examples in four equal categories: tags, colors, opening years and locations. City names come from the existing GeoNames extract, not new factual claims about real places. Within each category unordered answer pairs are disjoint across training, practice and final test. Test and practice use separate question templates; subjects A and B and individual words are familiar. Swapping values and queried subjects reduces fixed-answer shortcuts. The 80 anchors sample training prompts and are not a retention test of the v0.4 family.

Two byte-level rotary Transformers (width/layers 32/2 and 64/3, four heads, 96 context) ran 6,000 complete single-exchange updates at .002, then 1,000 at .0005 with the original data plus four copies of each missed practice question and its **reference** answer. Selection on practice exact count favored both review checkpoints. This overfit: despite better practice and training recall, both lost held-out accuracy. The test did not enter optimization or selection. Native greedy decoding uses 12 tokens. Per-case reports include both stages. The profiles use four repeated short prompts, one thread on x86-64, not Raspberry Pi timings.

`Grove-Span-v0.5.json` is a separate tanh word ranker. It learns query overlap and position features on the same 640 examples. It scored 64/64 on the templated set, where answers are always sentence-final and subjects appear first. It was developed after observing the Transformer results. It scored only **5/12** on `reading_transfer.jsonl`, a separate hand-written diagnostic with answers in varied positions. It always picks one word, even when no answer exists. Neither suite is a blind estimate of everyday reading ability.

Reproduce from the repository root, using the NumPy environment and compiled `grove` executable. The first command needs fresh work/output paths; the next two regenerate local selector and evaluation files against checked-in native releases.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 GROVE_ROLLING=0
python release05.py /tmp/reader-work /tmp/reader-export
python span_reader.py
python transfer05.py
python pi_profile.py --version v0.5 --threads 1 2 4
```
