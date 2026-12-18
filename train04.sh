#!/bin/sh
set -eu
w=${1:?fresh path}
python curriculum_v4.py "$w/data"
for spec in nano:12:.002 micro:12:.002 lite:14:.002 standard:5:.0008 plus:3:.0006 distilled:12:.002; do
 name=${spec%%:*}; rest=${spec#*:}; preset=$name
 set --
 if [ "$name" = distilled ]; then preset=nano; set -- --teacher "$w/micro/best.npz" --mix .3; fi
 python accelerate_grove.py "$w/data/train.jsonl" "$w/data/validation.jsonl" "$w/$name" --preset "$preset" --epochs "${rest%:*}" --lr "${rest#*:}" --decay --bucket --dropout .08 --batch 32 --merges 96 "$@"
done
