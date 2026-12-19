# Exact program evaluation

Select the v0.11 coder and use `/word37 question`. Same prompt as `/word`, separate evaluator: read decimal spellings directly, accept padded decimal integers and unary plus, preserve fractions after floor division and allow 8192-bit intermediates. The v0.35 benchmark remains unchanged.

`python compare37.py /tmp/decimal23 /tmp/grade.jsonl` compares v0.12 and v0.37 on distinct expression/reference pairs. IBM decimal cases via CPython (v0.23 selection and attribution; 4940 outside exact domain); annotated calculations from GSM8K test (OpenAI, MIT). Supplied equations, not predicted solutions. Development retest after inspecting six leading-zero failures; not independent evidence, not full decimal compliance or word-problem accuracy.
