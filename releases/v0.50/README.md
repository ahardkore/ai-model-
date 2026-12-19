# Paired evidence selection

`/bridge Where was the author of Riverbird born? | Riverbird :: Riverbird was written by Clara Stone. | Clara Stone :: Clara Stone was born in Bristol. | River travel :: The river is navigable.`

Provide 2–16 titled passages. The joint scorer adds combined query coverage and cross-document title mentions to independent document scores. With the optional v0.20 MobileBERT reader it extracts a span, otherwise it lists the selected passages. Selecting the v0.11 coder instead uses its synthesis function (not measured here). Source previews show the first 500 characters and may not include the extracted span.

Run `python compare50.py /tmp/src08/hotdev` and `python reader50.py /tmp/src08/hotdev`. Yang et al., HotpotQA [official display sample](https://github.com/hotpotqa/hotpotqa.github.io/blob/master/js/camera_ready_nd8_dev_sample100.json), CC BY-SA 4.0. Same development sample as v0.11 but now all available distractors included, 981 documents total, shuffled seed 50. Ignore provided distractor scores. Exact supporting pair ignores order; answer comparison uses normalized exact match across all 100, including eight yes/no items. Both sides use the same titles, texts and reader. The older supplied-support coder result is not a baseline for this task. No blind acceptance claim.
