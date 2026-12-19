# Exact decimal arithmetic — category check

The deterministic `/math` engine parses zero-padded integers, wider decimals and scientific notation exactly and supports adjacent parentheses as multiplication. No neural weights changed. This is not a word-problem score or a general release pass.

External data: Mike Cowlishaw / IBM General Decimal Arithmetic testcases, via [CPython 3.11](https://github.com/python/cpython/tree/8d9b7ff6335160b58fdef6085d804b80d624f707/Lib/test/decimaltestdata). Only test data downloaded; hashes in calculation23.py. The arithmetic engine was frozen before fetching the dd and dq suites. The first four files are development evidence. For the category check we used eight additional dd/dq files, same filters, removing previously seen expression strings and deduplicating within the holdout. No post-test calculator tuning. Independent source, not an exhaustive random population: related cases can be correlated and the Wilson interval is descriptive.

Scope: add, subtract, multiply and divide finite exact decimal values. Up to 64 digits on either side of the decimal point, exponents up to three digits, same syntax for expected output. No inexact, special-value or exception cases. Compare exact rational numeric value, not formatting, signed zero, precision flags or rounding-mode compliance. Across both file sets 4940 operation rows outside scope and 1870 holdout overlaps were excluded before scoring. Failures to produce a numeric answer count as misses. The local stress suite is supplementary, not independent. Tests call math07.calculate, not the neural model or natural-language dispatch.

Reproduce from the repository root with SymPy installed:

```
work=$(mktemp -d)
patch -s -o "$work/math_before23.py" math07.py < releases/v0.23/baseline.patch
PYTHONPATH="$work" python calculation23.py "$work/data" 252498289372832
python accuracy22.py --check
```

The patch reconstructs the pre-change calculator and its checksum is checked. The aggregate command still exits 1 because other categories remain blocked. `/accuracy` reports saved evidence, not a live retest.
