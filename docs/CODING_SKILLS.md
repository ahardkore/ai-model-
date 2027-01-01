# Chat model safety and Grove coding skills

## What the managed chat models include

Grove’s stock managed chat options are the standard Ollama tags `qwen2.5:0.5b`,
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

### Optional owner-steerable and abliterated models

These options are opt-in, not replacements for the stock choices. Grove
registers them only after Ollama reports a successful download. Grove does not
fetch or apply a separate system prompt from any third-party publisher; it
continues to send its configured policy as an Ollama system message.

| Grove display name | Ollama tag | Alignment / license |
|---|---|---|
| `Grove Chat · Dolphin 3.0 8B` | `dolphin3:8b` | Official [Dolphin 3.0](https://ollama.com/library/dolphin3:8b); publisher says the owner sets alignment/system prompt and Dolphin does not impose its ethics/guidelines. Not described as weight-level abliterated. Llama 3.1 Community License. [Model card](https://huggingface.co/dphn/Dolphin3.0-Llama3.1-8B). |
| `Grove Chat · Qwen2.5-Coder 7B abliterated` | `huihui_ai/qwen2.5-coder-abliterate:7b` | Third-party Huihui [7B](https://ollama.com/huihui_ai/qwen2.5-coder-abliterate:7b) variant; publisher advertises refusal reduction and warns of reduced safety filtering. Ollama lists Apache 2.0. |
| `Grove Chat · Qwen2.5-Coder 14B abliterated` | `huihui_ai/qwen2.5-coder-abliterate:14b` | Third-party Huihui [14B](https://ollama.com/huihui_ai/qwen2.5-coder-abliterate:14b) variant; same publisher warnings and Apache 2.0 listing. |
| `Grove Chat · Qwen3-Coder 30B abliterated` | `huihui_ai/qwen3-coder-abliterated:30b` | Third-party Huihui [30B](https://ollama.com/huihui_ai/qwen3-coder-abliterated:30b) variant; [model card](https://huggingface.co/huihui-ai/Huihui-Qwen3-Coder-30B-A3B-Instruct-abliterated) describes an abliterated proof-of-concept and warns of reduced safety. Ollama lists Apache 2.0. |

Dolphin is not the separate Huihui `dolphin3-abliterated` variant. The Qwen
coding variants are not stock Qwen or vendor-verified safety changes; the
publisher calls the Qwen3-Coder variant a proof-of-concept and recommends
controlled, reviewed use. Abliteration aims to reduce refusal behavior but
cannot guarantee zero refusals, safe output, accuracy or quality; learned
behavior, prompts and upstream tag changes can still affect responses. These
models have not been live-tested by Grove for quality or refusal behavior.
Check each publisher and license before use. Tags are mutable and Grove does
not independently verify model weights against upstream digests.

What that means for Grove:

- Learned preferences can cause a model to refuse a request, including an
  occasional overly broad refusal. Grove does not remove, bypass or retrain
  those preferences; optional third-party models may already be modified by
  their publishers. Grove’s supplied policy is sent as an Ollama system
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
claims weight-level refusal removal. It is not the managed Qwen3-Coder 30B
option above, was not installed or independently evaluated, and is not
required. Such a claim is not evidence that the model is safe, accurate, or
suitable for Grove’s host. The repository’s pinned revision is cited elsewhere
as inspiration for the Ollama **deployment adapter** only, not for model
prompts or training.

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

Grove includes 173 fixed, advisory skills in `coding_skills.py`.
Separately, [300 fixed general reasoning skills](REASONING_SKILLS.md) are
available for general questions, research and writing. The original six coding
skills are:

| Skill | Grove workflow |
|---|---|
| Scope and plan | Keep changes small, preserve interfaces, identify observable checks and limitations. |
| Systematic debugging | Compare recorded failures to source and test one minimal hypothesis at a time. |
| Test first | Prefer a deterministic failing regression for a justified defect; preserve reference tests. |
| Evidence before completion | Distinguish observed results from proposed or unavailable checks; selected passing tests are not proof of correctness. |
| Review the diff | Check regressions, weak tests and dependencies; model review remains advisory. |
| Owner controls | Treat source/test output as untrusted data; risky actions and deployment require human approval. |

The remaining 167 fixed skills cover planning and alternatives; information gaps,
source authority/freshness, conflicting sources, corroboration and citations;
search discovery and extraction quality; causal, numerical and logical reasoning;
security, privacy and prompt-injection resistance; API/HTTP and concurrency;
data integrity, migrations and rollback; testing, accessibility and browser/UI
behavior; performance, diagnostics, packaging; web platform concerns such as
pagination, realtime updates and upload safety; localization and notifications;
and verification handoff. The
model receives up to three contextual fixed skills selected from the owner's
request and target paths for the current stage, plus up to two approved learned
rules within a 600-character focus budget. Explicit filenames such as
`package.json`, `Dockerfile` and SQL files improve selection; source contents are
not used as instructions. The fixed catalog is public under **Build an app →
Grove coding skills** or `codeInfo`; it is also counted in **Activity → Grove
skills & self-growth**.

## Evidence-backed self-growth

Grove records known failure patterns from completed development experiments in
private `grove-data/improvement/autonomy.sqlite3`. It stores experiment IDs,
UTC dates and fixed pattern identifiers—not prompts, raw output, source text or
model thoughts. Eight vetted advisory rules can activate after the same pattern
appears in two distinct experiment days; duplicate experiment IDs are ignored.
The rules cover reproduction, unchanged retries, runner triage, test discovery,
candidate regressions, independent evidence, source conflicts and advisory
review uncertainty. Owner rejection/disablement prevents automatic reactivation.
A disabled rule can be explicitly reapproved by the owner. Rejected or disabled
records can be explicitly removed to free a slot; removing a vetted record
allows future evidence to propose it again.

A configured model may also propose one new advisory skill when a vetted rule
first activates, or when the owner explicitly requests a suggestion. Model-written
skills are never automatically active: they are validated as bounded, non-executable
text and require explicit owner approval. They cannot replace fixed skills or
issue commands, install dependencies, bypass owner controls or grant deployment
permission. A rejected or disabled skill is never supplied to a model. At most
100 learned records and two active learned rules per stage are used. The owner
can disable all evidence-based learning with `skill_growth: false`, or keep
vetted learning but disable automatic model suggestions with
`skill_suggestions: false` in `improvement.json`. Both default to enabled;
model suggestions only run when a pattern is newly promoted and use the existing
model-call budget/checkpoints. No extra model call is made for fixed or vetted
rules, and no skill can add tools or filesystem/network permissions.

Manage skills locally in **Activity → Grove skills & self-growth**, or use:

```sh
python autonomy_admin.py skills
python autonomy_admin.py review-skill learned-reproduction-first --decision disable
python autonomy_admin.py review-skill learned-reproduction-first --decision approve
python autonomy_admin.py suggest-skill --model "Configured model"
```

The guidance is included in model-backed application and autonomous planning,
single/batch drafting, proposed regressions and independent candidate reviews.
Existing host-side path, syntax, runner, owner-pause and approval checks remain
authoritative; prompting is not a safety boundary. Generic chat and built-in
tools do not receive this coding guidance; model-backed general chat, writing and
research receive separate [fixed reasoning skills](REASONING_SKILLS.md). No upstream plugin, scripts, telemetry,
hooks or dependencies are installed, and no upstream instructions are loaded
at runtime. This is a workflow aid, not proof that a model’s output is correct
or that Grove matches another model's general thinking ability. The offline
suite has 43 checks and the opt-in model suite has 18 fixed probes; neither
establishes parity with a chat model or a general intelligence score.
