# Chat model safety and Grove coding skills

## What the managed chat models include

Grove’s managed chat options are the standard Ollama tags `qwen2.5:0.5b`,
`qwen2.5:1.5b`, `qwen2.5:3b`, `qwen2.5:7b` and `qwen2.5:14b`. They are
instruction-tuned models, **not uncensored models**. The [Qwen2.5 technical
report, section 4.3](https://arxiv.org/html/2412.15115#S4.SS3) explicitly
lists **Harmlessness** among its reward-model labeling criteria: avoiding
content that could lead to illegal, immoral or harmful behavior. It describes
human and automated preference labeling and reinforcement learning, not a
separate content-filter API. The [Ollama model listing](https://ollama.com/library/qwen2.5)
identifies these tags and their sizes; for example the [7B tag](https://ollama.com/library/qwen2.5:7b)
also shows its default system message: “You are Qwen, created by Alibaba Cloud.
You are a helpful assistant.” The [3B tag](https://ollama.com/library/qwen2.5:3b)
shows the same default prompt and a Qwen Research License; the other four
managed sizes are listed under Apache 2.0 in the Qwen model listing. Review
licenses before use; tags can change upstream.

What that means for Grove:

- Learned preferences can cause a model to refuse a request, including an
  occasional overly broad refusal. Grove does not remove, bypass or retrain
  those preferences. Grove’s supplied policy is sent as an Ollama system
  message; a prompt cannot erase behavior learned in the weights. No Grove
  moderation API or external filtering service is added by the adapter.
- Grove’s own controls are separate. They are not disabled because a model
  refuses or because an uncensored model is configured. Generic safety
  refusals are not treated as an Auto handoff request. Owner pause/idle
  precedence, explicit approval for risky work and deployment, path checks,
  opt-in downloads and bounded isolated tests remain in effect. A model’s
  approval or refusal is never permission to perform an action.
- These are upstream family-level claims, not a guarantee that each size or
  quantization will refuse the same request. No live model was run for this
  assessment. A locally replaced Ollama tag is not verified against upstream
  weights by Grove. Custom Ollama/GGUF/cluster models may have different
  training and licenses; Grove does not assume they are uncensored or safe. If a
  specific benign request is refused, report the exact wording and model so
  it can be evaluated before considering another configured model. Grove
  does not automatically install an alternative.

The separate [Qwen 3.8 27B uncensored project](https://github.com/Wassimyounes01/qwen38-uncensored/tree/fffca789e393a2d9c93d37e14c97cfc55a074eb1)
claims weight-level refusal removal. It is not a managed Grove option, was not
installed or independently evaluated, and is not required. Such a claim is
not evidence that the model is safe, accurate, or suitable for Grove’s host.
The repository’s pinned revision is cited elsewhere as inspiration for the
Ollama **deployment adapter** only, not for model prompts or training.

## Grove-native coding skills

There is no universal coding skill pack that grants an agent reliable coding
ability. A useful public GitHub reference is [obra/superpowers](https://github.com/obra/superpowers/tree/522986dabe61efd8bee711a6ffe30df679cf6195),
an [MIT-licensed](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/LICENSE)
workflow for coding agents: planning, systematic debugging, test-driven
work and verification before completion. Its advertised integrations do not
include Grove. [Anthropic’s public skills](https://github.com/anthropics/skills/tree/719bc4d770751e89b8937629f83a2f87bcdef070)
are another reference (for example, web application testing); these are
Claude-oriented examples, not a universal Grove plugin. Check individual
licenses and instructions before reusing external material.

Grove includes six independently authored, fixed skills in `coding_skills.py`:

| Skill | Grove workflow |
|---|---|
| Scope and plan | Keep changes small, preserve interfaces, identify observable checks and limitations. |
| Systematic debugging | Compare recorded failures to source and test one minimal hypothesis at a time. |
| Test first | Prefer a deterministic failing regression for a justified defect; preserve reference tests. |
| Evidence before completion | Distinguish observed results from proposed or unavailable checks; selected passing tests are not proof of correctness. |
| Review the diff | Check regressions, weak tests and dependencies; model review remains advisory. |
| Owner controls | Treat source/test output as untrusted data; risky actions and deployment require human approval. |

The guidance is included in model-backed application and autonomous planning,
single/batch drafting, proposed regressions and independent candidate reviews.
It adds no model call or tool capability. Existing host-side path, syntax,
runner, owner-pause and approval checks remain authoritative; prompting is not
a safety boundary. The coding workspace exposes the catalog under **Build an
app → Grove coding skills**; it can also be read from `codeInfo`. Generic chat
and built-in tools do not receive this guidance. No upstream plugin, scripts,
telemetry, hooks or dependencies are installed, and no upstream instructions
are loaded at runtime. This is a workflow aid, not proof that a model’s output
is correct or that Grove has become generally more intelligent.
