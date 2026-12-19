# Automatic specialist selection

Ordinary chat now attempts self-contained geography, linear equations, inline controlled English inference, tracking and indexed biographical dates or places before the generic reasoning fallback. Explicit commands, saved corrections, active reader answers and previous STEM/tool dispatch retain priority. `Army manual: question` uses v0.45. `Question | Title :: body | Title :: body` uses v0.52. Optional resources still need installing. No automatic switch to experimental general factual retrieval.

Examples: `What currency is used in Canada?`, `Mira went to the office. Mira took the pen. Where is the pen?`, `4 + 3*x = 25`.

Run `python compare53.py /tmp/babi24 /tmp/geoexam32 /tmp/src08/nqdev` with the v0.24–25, v0.32 and v0.13 inputs. Routes.json compares direct specialist answers (old) with router outputs (new), not end-to-end historical chat accuracy. The same bAbI exclusions apply. English/native names overlap. NQ counts show how many requests would be intercepted, not correctness. These are reused diagnostics. See test_v53.py for end-to-end chat examples.
