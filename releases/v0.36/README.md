# Arithmetic retry experiment

With the optional v0.11 coder selected, `/word36` uses `/word` first, then tries `/word35` only when no program could be evaluated. A valid program can still misinterpret a question. A retry incurs a second model call and can replace a missing answer with a wrong one. Neither original command changed.

`/mathstatus` replays both orders on the paired v0.35 checkpoint. False is an attempted answer and never triggers fallback. Only null does. This is an offline estimate, not a separate execution or independent acceptance test. Prompt caching and numerical variation may change live outputs. See v0.35 for reproduction.
