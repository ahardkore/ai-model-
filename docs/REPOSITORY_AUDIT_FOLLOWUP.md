# Repository audit follow-up

This document records the fixes to the read-only repository audit. It is not
an exhaustive correctness, security, or scientific certification. No model
approval policies or tool-execution approval requirements were changed.

## Changes

1. Container snapshots use owner-only directory/file permissions. The container
   uses the invoking non-root UID/GID, or nobody when invoked by root. Root
   invocation assigns snapshot ownership to nobody. Network, read-only mounts,
   capability, process and memory restrictions remain in place. Real Docker
   execution still requires validation on the deployment host (including user
   namespace/remapping configurations).
2. Session database creation and existing database opens set owner-only file
   permissions without changing the process-global umask. Existing SQLite
   sidecars are also restricted when present. Parent directories remain the
   administrator's responsibility.
3. Multiplicative unit-conversion underflow and multiplication/division
   underflow in the new subject helpers produce range errors instead of exact
   zeros. Legitimate zero temperature conversions remain supported. This is not
   a general arbitrary-precision implementation: cancellation, floating-point
   rounding, every old scientific formula and every intermediate operation are
   not comprehensively covered.
4. Mandatory conversation content must fit the available budget. GGUF callers
   derive that budget from the engine context, with template/output headroom;
   oversized mandatory content gets an explicit error rather than silent
   truncation. Headroom is conservative, not exact template token accounting.
5. Project editing/removal preserves case-sensitive coach record identities.
   Existing duplicates are not automatically merged or deleted because their
   contents may differ.
6. Job polling validates persisted metadata/result shapes and owns the returned
   transport state rather than accepting a duplicate state field.
7. Coding Python checks compile but never execute source, catching context
   errors in addition to parse errors.
8. Single-file publication synchronizes the containing directory after rename.
9. Initial history pages include the maximum valid SQLite turn identifier.
10. Concurrent external editing remains an explicit limitation below.
11. DNS resolution runs in a timeout-bounded subprocess rather than relying on
    closing a socket that does not yet exist.
12. Native framing matches the Python protocol bound, allocation products are
    checked for overflow, and KV caches grow with live tokens rather than
    eagerly allocating the maximum context declared by a model. Non-finite
    projection input propagates NaN without undefined float-to-int conversion.
13. DOCX paragraph elements are detached after consumption rather than retaining
    cleared paragraph shells for the entire document.
14. Damaged Studio manifests are preserved and warned about without preventing
    recovery of other runs.
15. The current browser sends desired task state, making repeated delivery
    idempotent, and disables the affected checkbox while pending. Legacy toggle
    requests remain compatible; concurrent tabs still follow last-writer-wins.
16. Benchmark download validation uses explicit exceptions, including under
    optimized Python execution.

## Limits that cannot honestly be marked fixed by this patch

- A final file recheck and rename cannot guarantee against an unrelated editor
  writing between them. Writers must coordinate, or use separate worktrees.
  Grove's per-file saves are not multi-file transactions. Do not edit the same
  target concurrently. File replacement preserves ordinary permission bits,
  not a complete ownership/ACL/xattr metadata contract.
- Directory fsync improves filesystem publication durability; actual power-loss
  guarantees depend on the filesystem, mount configuration, storage firmware
  and hardware. No physical power-loss test was performed.
- Native cache allocation is demand-driven, not a total memory budget. Large
  real requests/models can still exhaust available memory. Pi/ARM and sanitizer
  coverage remain necessary; a local x86 compile is not ARM validation.
- OCR, peripherals, real model quality, independent scientific accuracy and
  device memory pressure require deployment-specific tests.
- The historical research/experiment files are not all supported entry points.
  Retiring or moving them requires a separate support-policy decision.
- Python dependency compatibility checks are not an advisory audit; absence of
  npm advisories does not establish supply-chain safety.

Regression tests use synthetic temporary data. No real user records are used,
no benchmark weights are downloaded, and no Docker daemon is required by the
new regression tests.
