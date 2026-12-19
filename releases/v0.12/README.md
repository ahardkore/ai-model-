# Assisted word problems

Follow v0.11 setup, select Qwen2.5 Coder and use `/word problem text`. `/program` keeps the v0.10 solver. Only explicit arithmetic assignments are interpreted, never executed as Python. Exact rational arithmetic cannot verify that the generated equations describe the question.

Run `OPENBLAS_NUM_THREADS=1 python compare12.py /tmp/grade.jsonl` with the GSM8K test file credited in v0.9. Seed 1212, 64 sampled without replacement. Old = program10; new = pretrained model plus calculator, no fallback. Exact numeric equality, abstentions counted as misses. 8 vs 23 correct, 17 fixed and 2 lost. New: 21 wrong and 20 abstentions. Approximate 95% Wilson interval for new accuracy: 25–48%. Previously benchmarked dataset, unknown pretrained overlap. Not a full test or a student weight update. Timing is host CPU, not Pi.
