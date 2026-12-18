#!/bin/sh
set -eu
work=${1:?Supply a fresh work directory}
mkdir "$work"
python curriculum.py "$work/corpus"
for size in nano micro lite; do
    python accelerate_grove.py "$work/corpus/train.jsonl" "$work/corpus/validation.jsonl" \
        "$work/grove-$size" --preset "$size" --epochs 18 --dropout .1 --lr .002 \
        --decay --patience 4 --checkpoint --batch 32 --merges 64
done
OMP_NUM_THREADS=1 python package_models.py "$work" "$work/export" --version v0.2
OMP_NUM_THREADS=1 python lab_hybrid.py "$work/export/models/Grove-Lite-v0.2.grove" > "$work/export/releases/v0.2/hybrid.json"
