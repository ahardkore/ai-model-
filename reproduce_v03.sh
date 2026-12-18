#!/bin/sh
set -eu
work=${1:?Supply a fresh work directory}
mkdir "$work"
python curriculum_v3.py "$work/corpus"
for size in nano micro lite standard; do
    epochs=16
    lr=.002
    if [ "$size" = standard ]; then epochs=6; lr=.0008; fi
    python accelerate_grove.py "$work/corpus/train.jsonl" "$work/corpus/validation.jsonl" \
        "$work/grove-$size" --preset "$size" --epochs "$epochs" --dropout .08 --lr "$lr" \
        --bucket --decay --patience 4 --checkpoint --batch 32 --merges 96
done
OMP_NUM_THREADS=1 python package_v03.py "$work" "$work/export"
