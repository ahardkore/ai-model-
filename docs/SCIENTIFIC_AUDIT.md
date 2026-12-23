# Scientific correctness audit — first pass

## Scope

Focused review of the new deterministic STEM paths and their fast routing:
case-sensitive units, input representation, temperature differences, propagated
uncertainty, ordinary least-squares fitting and ideal electronic reactance.
This is not an exhaustive validation of every legacy specialist, external
reference dataset or language-model answer. No device, live circuit, clinical,
laboratory or structural validation was performed.

## Confirmed issues and repairs

| Issue | Previously reproducible behavior | Repair |
|---|---|---|
| SI case destroyed by fast router | `convert 1 Mm to m` returned `0.001 m` | Preserve symbol case; unknown fast-path symbols defer to the established unit specialist. |
| Nonzero quantity underflow | `1e-999 m` became `0 m` | Reject nonzero lexical inputs outside floating-point range, including nonzero measurement uncertainties. Actual zero remains accepted. |
| Absolute temperature used as difference | Aliases such as `celsius` bypassed the spelling-specific check in heat calculations | Inspect the parsed unit's zero in base units, rejecting offset absolute units. Kelvin and explicit delta units remain supported. |
| Tiny denominator squared | First-order uncertainty for a ratio could divide by zero after squaring a small nonzero denominator | Compute the equivalent derivative term `(a/b)*(ub/b)` without explicitly squaring the denominator. |
| Zero product derivative | Two zero-valued uncertain factors displayed vanishing first-order uncertainty without a case-specific caution | Warn explicitly that higher-order uncertainty is missed; do not invent a confidence bound. |
| Fit scale-ratio overflow | Extreme scale differences and zero covariance could produce a nonfinite intermediate for a finite slope | Reorder scaled multiplication/division and reject detected slope underflow with rescaling guidance. |
| Inductive reactance intermediate overflow | `2*pi*f` could overflow before multiplication by a tiny inductance | Multiply frequency and inductance first; retain finite/nonzero-result validation. |

## Independent regression evidence

`tests/test_scientific_audit.py` includes explicit regressions for these defects,
30 seeded ordinary linear fits cross-checked against exact rational normal-
equation references, and unit-rescaling invariance for ratio uncertainty.
These are independent reference calculations for small benign datasets, not a
claim of exhaustive numerical stability or a general mathematical proof.

Existing tests also exercise divider current/power conservation, textbook
uncertainty examples, units and negative/zero-domain boundaries, and every
catalog example. Browser tests exercise the actual authenticated HTTP route,
lazy subject catalog and text-only results.

## Remaining limitations / recommended follow-up

- Float arithmetic and ten-digit formatting do not guarantee experimental
  precision; extreme scale combinations can still require rescaling.
- First-order propagation ignores covariance and higher-order effects. The zero-
  product warning is not a complete nonlinear-reliability detector.
- Dimension matching cannot distinguish every physical semantic quantity or
  establish model validity. Inputs still require correct meaning/context.
- Regression assumes equal-weight observations and negligible x uncertainty;
  residual diagnostics are not causality or uncertainty certification.
- Electronics component ratings, thermal conditions, transient behavior and
  real hardware remain unchecked as documented in each result.
- Broader independent formula coverage and external subject-matter review are
  still warranted before safety-critical use.
