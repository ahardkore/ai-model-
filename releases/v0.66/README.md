# Tracking shared movement and pronouns

Try `Jo picked up a pen. Jo and Lee walked to the lab. Then they moved to the park. Where is the pen?` or `/track Jo and Lee went to the lab. Afterwards they walked to the park. | Where is Jo?`.

An English subject resolver expands shared movements into individual events for the original chronological ledger. He/she means the immediately preceding single subject; they means the last explicit group continued without an intervening subject. No gender inference, singular they, implicit group formation, joint object ownership or general pronoun understanding. A change of referent can produce an incorrect result. No model weights changed.

`sha256sum -c releases/v0.66/current.sha256` and `python compare66.py /tmp/b66` reproduce the comparison. [bAbI English 10k mirror](https://github.com/1202kbs/MemN2N-Tensorflow/tree/4eec02fc619f96555a5f686fc7463d8a78f681a2/bAbI/en-10k) (Weston et al.). Training examples informed grammar; solver and evaluator hashes recorded before downloading tests. Prior questions and supporting annotations removed. Exclude duplicate story/question strings within each task and training overlaps. Literal answer, abstentions counted wrong. Compare track24 to track66 and check route53 separately. Results and data hashes in results.json.

New tasks 11–13: 0 → 2959/2959, excluding 41. Nominal Wilson 95% lower bound 99.87%, above the 85% reading target for this narrow synthetic slice. Questions share stories and templates; not independent evidence of general reading accuracy. Regression tasks 1–3 retained 2983/2983. Object handling with group moves checked separately by unit test, not the new benchmark.

`frozen.sha256` preserves the original audit hashes. The current route53.py also directs manual questions to v78.
