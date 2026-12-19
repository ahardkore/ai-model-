# Grove v0.10 — specialist accuracy update

These are paired re-evaluations on previously used public datasets, not new blind tests, a general-chat score or a claim about Qwen. Grove's default **local** paths changed; language model weights, the explicit symbolic calculator and the optional Qwen choice engine did not. Inference uses NumPy and the v0.9 resources, plus ~1.5 MiB of new files. Training is separate.

## Results

| Measurement | v0.9 | v0.10 | Fixed / regressed |
|---|---:|---:|---:|
| GSM8K test, exact rational result, 1,319 | 69 | 148 | 106 / 27 |
| ARC Easy test, 2,362 | 879 | 1,093 | 379 / 165 |
| ARC Challenge test, 1,161 | 371 | 353 | 108 / 126 |
| OpenBookQA test, 474 | 193 | 202 | 47 / 38 |
| CommonsenseQA dev, 1,221 | 487 | 473 | 65 / 79 |
| SQuAD 1.1 dev, normalized exact with gold paragraph, 10,570 | 4,453 | 4,678 | 752 / 527 |
| HotpotQA dev display sample, both supports, 100 | 11 | 10 | 2 / 3 |

- **Arithmetic:** [results](arithmetic.json). Compare `/program09` and `/program`. 1,283 attempts for each (36 nonanswers); precision among attempts rose from 5.4% to 11.5%, still very low. `/word` now uses the same new model, not the much narrower v0.7 predictor (available as `/word07`). On the first 1,000, 51 → 113; remaining 319, 18 → 35. The controlled count/percentage rules are included in the new system. These metrics are for the solver output, not downstream natural-language routing. Check the proposed expression, especially for quantities with different units, negative amounts and repeated numbers. Use `/math` when the expression is known.
- **Choices:** [results](choice.json). Same training sets and 51 normalized test stem exclusions as v0.9. ARC + OpenBookQA pooled: 1,443 → 1,648 of 3,997. Not all categories improved; run `/choose09` for the previous semantic ranker. The new system uses a sparse table of 565,847 word-pair counts from 77,849 unique training-context fragments (no validation/test context). These are retrieved text fragments, not verified evidence. Features for the fit and internal selection split both use this unlabeled train-only table. Train labels and the original v0.9 semantic features train an additional scorer. Its logits combine with half-weight v0.9 logits. Exact source labels and test paragraphs are not inference inputs.
- **Reading:** [training log](reader.json), [results](reading.json). Seed 1010, 36,000 training questions in three 12,000-item chunks, four passes each. Separate validation articles from the train split select by loss. Three residual context layers use strides 1, 2 and 4 on question-dependent features. Scores blend 75% new, 25% prior. The reader still returns a contiguous phrase even when there is no answer. Full dev token F1 53.40% → 55.17%; 3,393-question v0.9 slice 1,425 → 1,507 exact. These are not end-to-end book retrieval measurements. Host median 2.14 → 2.38 ms per supplied paragraph, not Raspberry Pi measurements.

## Reproduction

See [v0.9 data and licenses](../v0.9/README.md) and [v0.8 source inputs](../v0.8/sources.json). Use the same training data and prior Grove models. Task models ship with the repository. Commands below **overwrite** the corresponding v0.10 models; use a clean working copy. Training environment: Python 3.11, NumPy 1.26.4, PyTorch 2.6.0 CPU, SciPy 1.15.3 for counting. PyTorch and SciPy are not needed by the deployed predictors.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
P=.venv/bin/python
$P fetch08.py /tmp/input10 qa2.zip cqtrain cqvalid hotdev
$P train10.py /tmp/grade-train.jsonl /tmp/grade.jsonl
$P science10.py /tmp/input10
$P reader10.py /tmp/train-v1.1.json
$P evaluate10.py /tmp/dev-v1.1.json /tmp/input10/hotdev
```

Arithmetic fitting uses five question-hash folds to build candidate banks excluding each fit fold, plus a sixth for checkpoint selection. Only questions with a reachable answer contribute to ranking loss (2,063 fit, 445 selection). The network scores candidate structure, intermediate rational values, linguistic cues and nearest-template support. It marginalizes over candidates with the right result; a correct number need not imply correct reasoning. At evaluation it draws templates from the full v0.9 train-only bank, never test solutions. Model and input digests are recorded in reports.

Credits as in v0.8–0.9: OpenAI GSM8K ([MIT](../v0.9/GSM8K-LICENSE.txt)); AllenAI UnifiedQA IR10V8 training retrieval contexts and ARC/OBQA questions, CommonsenseQA; MinishLab Potion; Rajpurkar et al. SQuAD 1.1 and Yang et al. HotpotQA. Extract weights and SQuAD/Hotpot-derived results are shared under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). No raw retrieved passages are included in the new tables.
