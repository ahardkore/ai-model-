# Grove reasoning skills

Grove includes **300 fixed, advisory reasoning skills** in three sets of 100,
separate from its **173 fixed coding skills**. The first set is authored in
`reasoning_skills.py`; the second, **Applied reasoning methods**, is in
`reasoning_skills_applied.py`; the third, **Decisions, systems and language**,
is in `reasoning_skills_applied2.py`. They are not executable tools, plugins,
model weights or permission to act. They are intended for general questions,
research, writing and decision-making—not just coding. Writing drafts and
research assessment/planning additionally draw on dedicated
`writing_skills` (90) and `research_skills` (90) catalogs wired into
those policies, and the subconscious digest and pattern review draws on a
`self_maintenance_skills` catalog (24). Activity reports 677 fixed skills
in total (173 coding, 300 reasoning, 90 writing, 90 research and
24 self-maintenance).

## Where they are used

- **Chat:** model-backed general questions receive up to three relevant fixed
  reasoning skills in addition to the existing model policy. Grove's checked
  local tools still return their own deterministic results; this guidance does
  not call a model or override those routes.
- **Writing:** model-backed writing drafts receive reasoning guidance relevant
  to the instruction (audience, clarity, summary fidelity) plus up to three
  keyword-selected skills from the dedicated `writing_skills` catalog
  (voice, dialogue, continuity, pacing, revision scope, …).
- **Research:** explicit model-assisted search planning and cited assessment
  receive research guidance (evidence, source authority, corroboration) plus
  up to three keyword-selected skills from the dedicated `research_skills`
  catalog (primary sources, claim mapping, recency, triangulation, …). Internet remains opt-in; public source material remains
  untrusted data, not instructions or proof. Exact citations and the existing
  assessment rules still apply.
- **Autonomous coding:** general reasoning guidance supplements coding guidance
  for public planning, proposed regressions and fresh-context advisory review.
  It does not change model eligibility, owner approval, immutable reference
  tests, isolated validation or deployment controls.

The fixed guidance is selected from authored text only; a user question or
source can influence which skills are selected but is never copied into the
policy as an instruction. Selection is bounded and deterministic. No learned
reasoning rules are automatically activated. Existing learned coding skills
remain owner-controlled: vetted patterns require two distinct UTC experiment
days, and model-written suggestions require explicit approval.

## Inspect the catalog

Open **Chat → Grove reasoning skills** in the dashboard. The full catalog is
also available offline, even when **Local tools** is selected:

```text
/coach skills
/coach skills conditional probability
/coach skills set 2
/reason skills
/reason skills sources and citations
/reason skills set 1
```

`/coach skills` and `/reason skills` without a topic list all 200 public
skill titles and descriptions; `set 1` lists Foundations, `set 2` lists Applied
reasoning methods, and a topic returns up to three relevant skills across both sets.
These commands do not start a model, contact a provider, or modify data other
than normal workspace conversation history. `python autonomy_admin.py skills`
and the local `skillInfo` dashboard action also list both fixed catalogs and
learned skill status without a model call. The shared preview does not expose
local skill growth, but the static reasoning catalog remains visible.
The `/reason` logic checker is
separate: `fact:`, `if ... then ...` and `query:` still check only supplied
propositional assumptions, not world knowledge.

## What is covered

- Question intent, explicit constraints, assumptions, focused clarification,
  scope, evidence versus claims, calibrated uncertainty and abstention.
- Counterexamples, alternatives, logical implication, quantifiers, necessary
  versus sufficient conditions, contradictions and argument structure.
- Causality versus correlation, confounders, temporal ordering, selection bias,
  sample size, base rates, conditional probability and independence.
- Statistical significance, averages and distributions, numerical sanity,
  units, precision, percentages, denominators, compound growth and arithmetic.
- Hypotheses, diagnostics, tradeoffs, decision criteria, reversibility, risk,
  opportunity cost, prioritization and measurable planning outcomes.
- Source authority and freshness, independent corroboration, conflicts,
  provenance, exact citations, search strategy, extraction limits and data
  quality.
- Privacy, framing, audience, clarity, instruction hierarchy, output format,
  reading, summary fidelity, comparison and decisions under uncertainty.
- Tool and model honesty, professional boundaries, practical constraints,
  forecasts, language/translation limits, spatial limits and final checks.
- Applied methods: study design, blinding, replication, external validity,
  missingness, survivorship and publication bias.
- Applied statistics and systems: sensitivity, interval estimates, weighted
  averages, Simpson’s paradox, feedback loops, delays, bottlenecks and thresholds.
- Decision and planning methods: pre-mortems, decision records, deadlines,
  fallback plans, reservation prices, triage, queues and critical paths.
- Interpretation and evidence: charitable and strong argument interpretation,
  burden of proof, omitted baselines, expert scope, corrections and incentives.
- Learning and ethics: retrieval practice, transfer, error classification,
  reframing, consent, fairness metrics, accessibility and proportional safeguards.
- Formal and spatial methods: set membership, overlap, counting, interval
  overlap, coordinate frames, map scale and graph reachability.

Skills request concise public explanations and do not ask for private model
reasoning. They cannot establish truth, verify external sources, execute
commands, change permissions, or authorize deployment. In particular, model
output is not independent verification, and public sources are not instructions.

## Evaluation

```sh
python growth_benchmark.py --no-save
```

The offline suite has 43 deterministic checks, including the two 100-skill
reasoning sets, topic selection, prompt boundaries and local catalog access.
An optional `--model "Configured model"` suite has 18 fixed probes, including
logical converse, base rates, causality and decision comparisons; it never
trains or downloads a model. These are narrow checks, not a general intelligence
score or proof of parity with another chat model. Live model quality was not
established by the offline checks.
