# Nominal battery-bank calculations from chat history

1. My shed battery bank contains four 12-volt 100Ah batteries connected in series.
2. What is the total voltage of my shed battery bank? → 48 V
3. What is the capacity of my shed battery bank? → 100 Ah
4. What is the energy of my shed battery bank? → 4800 Wh

Use a full replacement statement to update a configuration or supply missing wiring or capacity. The latest recognized user statement with the same bank name in the current session wins. Unsupported wording can leave an older configuration active. Exact template matching, not model training or semantic inference. Identical batteries in a single series or parallel arrangement only; no mixed wiring, losses or usable runtime estimates. `python -m unittest test_v59` checks 48 generated formula cases plus dialogue and missing-data behavior. These are regression checks, not independent accuracy evidence.
