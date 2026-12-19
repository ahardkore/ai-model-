# Physical conversions, not general science QA

Use `/convert 60 rpm to Hz`, `/convert 1 m3 to L` or `/convert 32 F to C`. C and F retain electrical meaning with electrical destinations. Swedish cooking measures follow the source conventions. A year is a Julian year, not calendar arithmetic. Nothing was trained.

External numeric assertions from [convert-units](https://github.com/convert-units/convert-units/tree/3de065f71126eb0c1d82f9f154d309012fcdf8ee/src/definitions/__tests__), license included. No upstream code executed. Unit names were inspected before coding. Length examples were previewed so the entire length file is excluded. Also excluded: digital, counting, parts-per, reactive power and reactive energy. 727 assertions less 131 out of scope/previewed, 72 identical-unit checks and 37 repeats = 487 across 24 groups. Comparisons use 0.1% relative or 1e-9 absolute tolerance, not upstream display rounding. Unsupported conversions count as misses. Correlated conversions and uneven category sizes limit Wilson interval interpretation.

Frozen first evaluation: 460/487 vs 318/487; uses the 80% science threshold only for physical conversion. After reviewing failures, fixed angular frequency vs cycles, water column, time and Swedish volume handling. Retest 481/487 is not independent. All six remaining reference disagreements count against the score. They concern two conductivity scale factors, two watt-second conversions, newton to pound-force and cubic meters/year to liters/second. For instance 1 Wh = 3600 Ws, so 1 Ws = 1/3600000 kWh, not 0.000277778 kWh.

From the repository root with Pint and project dependencies installed:

```
work=$(mktemp -d)
patch -s -o "$work/science_before26.py" science07.py < releases/v0.26/baseline.patch
PYTHONPATH="$work" python compare26.py "$work/units.tgz"
patch -s -o "$work/science07.py" science07.py < releases/v0.26/frozen.patch
cp compare26.py "$work/"
PYTHONPATH="$PWD" python "$work/compare26.py" "$work/units.tgz"
```
