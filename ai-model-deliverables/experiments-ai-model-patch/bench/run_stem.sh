#!/bin/sh
# Plain vs lean on the six-subject corpus, 3 seeds each. Run from the patch folder.
# plain = RoPE, clip 1, warmup 50 at lr .003; lean = plain + --qk-norm --relu2 --warmdown .8 --weight-decay .1 at lr .006
# (the rates set in advance in the public-corpus README). 6000 steps, width 128, 3 layers, context 64.
set -e
OUT=data/stem-runs
for seed in 1 2 3; do
  /tmp/venv/bin/python /tmp/ai-model-/tiny.py data/stem-corpus/train/*.txt $OUT/plain-s$seed.npz \
    --validation data/stem-corpus/val --rope --warmup 50 --width 128 --context 64 --layers 3 \
    --steps 6000 --learning-rate .003 --seed $seed --eval-tokens 0 --report $OUT/plain-s$seed.json \
    > $OUT/plain-s$seed.log 2>&1
  /tmp/venv/bin/python /tmp/ai-model-/tiny.py data/stem-corpus/train/*.txt $OUT/lean-s$seed.npz \
    --validation data/stem-corpus/val --rope --warmup 50 --qk-norm --relu2 --warmdown .8 --weight-decay .1 \
    --width 128 --context 64 --layers 3 --steps 6000 --learning-rate .006 --seed $seed --eval-tokens 0 \
    --report $OUT/lean-s$seed.json > $OUT/lean-s$seed.log 2>&1
done
echo DONE > $OUT/DONE
