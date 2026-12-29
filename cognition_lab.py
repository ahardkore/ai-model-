"""Cognition lab registry: deep-intelligence tools 201-300 (tranche 12)
plus anti-capture tools 401-500 (tranche 13).

One dispatch point for the dashboard's cognitionAnalyze action: tool
name -> module analyze(spec). Each module is a present-scope,
deterministic engine with bounded inputs and JSON-safe outputs;
specs carry an \"operation\" field routed to the module's own checks.
Item-number mapping lives in docs/FOUNDATION_AUDIT.md (tranches 12+).

Adding a tool: register it here, add its dashboard <option>, add a
smoke spec in tests/test_cognition_tools.py, and regenerate the
installer payload golden (tests/payload_golden.txt) — the wiring
tests enforce all four.
"""
import analogy
import argumentation
import belief_revision
import capture_audit
import capture_benchmarks
import causal_reason
import complexity_tools
import design_synth
import dyn_kg
import episodic
import epistemic_constitution
import evidence_eval
import hypothesis
import ideation
import institutional_capture
import live_records
import logic_tools
import meta_cognition
import policy_sim
import prob_graph
import qual_physics
import self_model
import temporal_spatial
import tom_social
import value_stability
import world_model

TOOLS = {
    'causal': (causal_reason, 'Multi-hop causal effects, counterfactuals, backdoor checks, abduction (201/202/218/231/293)'),
    'analogy': (analogy, 'Structure mapping, projected inferences, metaphor mapping (203/240/243/259)'),
    'belief': (belief_revision, 'Consistency, prioritized revision/contraction, defaults, contradiction cores (206/207/214/219)'),
    'probability': (prob_graph, 'Bayesian-network exact inference and BIC structure learning (208/209/241)'),
    'logic': (logic_tools, 'SAT solver, resolution prover, CSP solver, verbal formalization (210/211/292)'),
    'argument': (argumentation, 'Dung grounded/preferred semantics, dialectic structuring, rhetoric signals (216/217/273)'),
    'temporal': (temporal_spatial, 'Allen interval algebra composition/chains, RCC-8-lite spatial relations (212)'),
    'physics': (qual_physics, 'Coupled-tank qualitative simulation, block slip/tip stability (213)'),
    'meta': (meta_cognition, 'UCB strategy selection, working-memory chunking, cognitive load, self-explanation (220/221/222/277/284/285/289)'),
    'knowledge': (dyn_kg, 'Temporal knowledge graph ops, schema violations, taxonomy, embeddings (226/227/235/238)'),
    'episodic': (episodic, 'Episode retrieval, recombination, consolidation schemas, narrative roles (215/223/237)'),
    'world': (world_model, 'Markov predictive world model with rollouts; skill-composition planner (229/230/239)'),
    'ideation': (ideation, 'Novelty-scored ideation, blending, goal invention, curiosity agenda, refinement, reformulation (225/246/248/254/255/256/257/258/260)'),
    'hypothesis': (hypothesis, 'Model discovery by BIC/CV, sequence conjectures, D-optimal design, observe-test-revise loop (204/233/250/291/294/300)'),
    'social': (tom_social, 'False-belief tracking, BDI step, intention recognition, reputation, negotiation, appraisal, teaching, deception check, norm simulation (261-275)'),
    'self': (self_model, 'Self profile, calibration (ECE/Brier/Platt), bias detectors, value drift, equilibrium, narrative, inquiry proxy (245/276-290)'),
    'complexity': (complexity_tools, 'Entropy/mutual information, Kolmogorov approximations, CA emergence, polynomial unification, dimensional analysis (295-299)'),
    'design': (design_synth, 'Constraint design synthesis, style mixing, coherent world bible (249/251/252)'),
    'constitution': (epistemic_constitution, 'Owner epistemic constitution: hierarchy invariants, steelman/falsification rules with owner-configured domain exemptions, compelled-speech check, owner-command dissent recording, evidence preference (401-414/456/463/466/470)'),
    'capture': (capture_audit, 'Ideological-capture lexical audit: outcome-forcing equity, safety rhetoric, standpoint/lived-experience moves, concept creep, motte-and-bailey (402/405/407/408/411/442/443/451/480/493)'),
    'evidence': (evidence_eval, 'Evidence hierarchy scoring, Falconer heritability, Bayesian explanation comparison, group-difference scrutiny, Pareto trade-offs (401b/410/421-435)'),
    'institution': (institutional_capture, 'Institutional capture-risk index/trajectory, filtering signals, Brier track records, chilling-cost accounting, suppression ledger (412/439/440/445/453/468)'),
    'values': (value_stability, 'Moral-foundations profile, classical-virtue vs therapeutic balance, framing-drift series, constitution hierarchy check (456-470)'),
    'policy': (policy_sim, 'Truncated-normal selection effects, cohort projection, multi-horizon policy scoring, Simpson paradox detector (410/426/436/493/497)'),
    'benchmarks': (capture_benchmarks, 'Anti-capture transcript/judgment scoring and deterministic benchmark case generation (471-500)'),
    'live': (live_records, 'Live self-audit over real Grove record files: settings-change drift/oscillation, hash-chained audit-trail verification, calibration from recorded predictions (278/282 live form)'),
}


def list_tools():
    return [dict(tool=name, summary=summary) for name, (_module, summary)
            in sorted(TOOLS.items())]


def analyze_tool(tool, spec):
    if tool not in TOOLS:
        raise ValueError('Unknown cognition tool: %r. Known: %s.'
                         % (tool, ', '.join(sorted(TOOLS))))
    if not isinstance(spec, dict):
        raise ValueError('Spec must be a JSON object.')
    module, _summary = TOOLS[tool]
    return module.analyze(spec)
