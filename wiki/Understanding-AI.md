# Understanding AI (in Grove terms)

No mathematics in this page. It explains the ideas Grove relies on, in
the order a question travels through them.

## A language model predicts the next token

A **token** is a chunk of text — part or all of a word. A language model
reads the text so far and predicts a likely next token, appends it, and
repeats. Fluent text is the result of good prediction, not of
understanding in the human sense. Everything else on this page follows
from that one mechanism.

## Context is the model's whole short-term memory

The **context window** is all the text the model can "see" at once:
your message, the conversation so far, retrieved passages, system
instructions. Bigger windows hold more, but they cost memory and time —
which is why Grove caps context sizes on small boards and releases idle
models. When something falls out of the window, the model effectively
forgets it, however well the conversation went.

## Training vs. inference

- **Training** is learning the weights (the numbers that encode the
  model's patterns). It is expensive, done rarely, and in Grove's case
  done by downloading models other people trained — or by training tiny
  native models on-device from small corpora.
- **Inference** is using a trained model to answer you. Every chat
  message is inference. Adding a document or a pack is *not* training;
  it is retrieval (next section), and it takes effect immediately.

## Size, parameters and quantization

Models are measured in **parameters** (billions of weights: 0.6B, 8B,
30B…). More parameters generally means better language ability and
more memory. **Quantization** stores weights in fewer bits (GGUF files
are commonly 4-bit), shrinking both size and quality somewhat: an
8B model at 4-bit needs roughly 5 GB — fine on a desktop, impossible on
a 512 MB Zero W. That arithmetic is why Grove's profiles refuse models
a machine cannot hold instead of trying and swapping.

## Finding before answering (retrieval)

Grove often answers in two steps:

1. **Find** relevant passages — in your documents index or the
   reference packs — by matching meaning, not just keywords
   (**embeddings** turn text into coordinates; nearby coordinates mean
   similar meaning).
2. **Answer** using those passages, with sources shown.

This is why a tiny native model can answer questions from a large pack
accurately: the *finding* was done by the index; the model mainly
composes. It is also why a missing document means an honest "not
found" instead of a confident invention — when retrieval works as
intended.

## Fluent is not the same as true

Because models predict likely text, they can state falsehoods in
perfect grammar (**hallucination**). Defences in Grove: prefer
retrieved passages with visible sources; check web results against
their origins; treat any model's certainty as style, not evidence.
Instruction-tuned models may also refuse benign requests because of
their safety training; Grove's own policy is separate (see
[Models and Training](Models-and-Training.md#chat-models-via-ollama)).

## Tiny native models vs. large models

Grove's `.grove` models are trained from scratch on small corpora.
They are fast, fully offline, and run on a single-core board — and they
sound literal, because their whole world is their training text. Large
downloaded models (Ollama, cluster workers) write far more flexibly
but need memory, power and usually a bigger machine. Grove routes by
what each machine can actually run; there is no single "best" model,
only fits.

## "It improves itself" — what that actually means

Grove's improvement loop is a piece of engineering, not a waking mind:
it drafts a change, runs tests, reads the results, and keeps or
discards the change under operator-set limits, with a pause control
that always wins. It does not learn new abilities while chatting, and
it does not want anything. The honest long version:
[Is Grove Sentient?](Is-Grove-Sentient.md).

## Growing a cluster vs. growing a model

Adding machines (workers) grows Grove's *capacity* — more models
served, more jobs in parallel. It does not make any single model
smarter. Enrollment is manual by design; see
[Workers and Clusters](Workers-and-Clusters.md#trust-boundaries).
