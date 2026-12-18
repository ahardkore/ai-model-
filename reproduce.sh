#!/bin/sh
# Run from this checkout with the optional training environment activated.
set -eu
work=${1:?Supply a new work directory}
mkdir "$work"
python foundation.py "$work/corpus"
for size in nano micro lite; do
    python accelerate_grove.py "$work/corpus/train.jsonl" "$work/corpus/validation.jsonl" \
        "$work/grove-$size" --preset "$size"
done
OMP_NUM_THREADS=1 python package_models.py "$work" "$work/export"
