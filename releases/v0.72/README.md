# Rejected rounding experiment

Using [v71 setup](../v0.71/README.md), run `OPENBLAS_NUM_THREADS=1 python -c "import cross71, contextual72, pathlib, json; print(json.dumps(cross71.run(pathlib.Path('/tmp/m67'), solver=contextual72.predict),indent=2))"`. Development retest of ASDiv folds 1–4. 594 vs 585 for v71, with multiple-operation accuracy unchanged. Below target; rounding on broad question wording can also incorrectly discard fractional results. Not routed.
