# Yes/no document comparisons

Select [Qwen2.5 Coder 1.5B Q4](../v0.11/README.md) and try `Are both A and B rivers? | A :: A is a river. | B :: B is a mountain.` Also works with `/bridge52`. Questions beginning with are/were/do/did/have/can/will containing both or same and no “or” use Qwen on the top two passages. Nonbinary output falls back to the existing reader. Local tools is unchanged. Excerpts show the start of each passage; generated judgments are not verified.

`OPENBLAS_NUM_THREADS=1 python compare62.py /tmp/src08/hotdev` with Qwen and MobileBERT, same [v50](../v0.50/README.md) distractor shuffle and normalized exact answers. Development retest after inspecting question forms: 42 → 49/100, 7 fixed, none lost. Of eight routed cases six had yes labels; always yes would get six, Qwen got seven. This sample is too small to establish generalization. No new weights trained.
