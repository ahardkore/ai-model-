# Army manuals: experimental Grove Lite and offline excerpts

`/manual leader development` searches all 2,260 cleaned passages, including validation text, and displays the best two with manual ID and local excerpt number (not a page citation). This is retrieval, not model recall. Select Grove Manuals v0.21 for experimental text continuation. The separate 655,744-parameter native model was trained from scratch, not instruction tuned. It can repeat index entries and produce incorrect text. No QA accuracy claim.

Source: U.S. Department of the Army, via [kevinvwong/APD fm-md](https://github.com/kevinvwong/APD/tree/859edecaa148a82f42e02bc6e6200b4e02fe68dd/fm-md). FM 1 (Army profession), FM 6-22 Developing Leaders, FM 7-0 Training, FM 7-22 Holistic Health and Fitness. These are unofficial Markdown transcriptions, not authoritative current editions. See manuals21.py for file names, archive hash and filtering and sources.json for individual digests. Text only; headings, short fragments, some damaged text, tables and repeated passages removed. Errors and run-together lines remain. Validation is a deterministic roughly 10% passage split, not independent publications.

From root with PyTorch and NumPy installed:

```
python manuals21.py /tmp/army21
python pretrain09.py /tmp/army21/train.txt /tmp/army21/valid.txt /tmp/army21/run --preset lite --batch 8 --length 128 --epochs 4 --merges 1024 --lr .001 --seed 21
cp /tmp/army21/run/int8.grove models/Grove-Manuals-v0.21.grove
```

The repository includes the INT8 export and compressed lookup passages. run.json records pre-quantization next-token losses and split checksums. No other model weights were modified.
