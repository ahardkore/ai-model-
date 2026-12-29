# How Grove Works

Grove is a **coordinator plus workers**. One machine — the **main Grove
machine** — runs the dashboard people interact with. Other machines can
join as **workers**, contributing the models they run to the cluster.
Any single machine can also run Grove on its own; clustering is an
addition, not a requirement.

## The coordinator's jobs

The main machine keeps the state of the conversation:

- the dashboard and its settings;
- chat history and routing state;
- the documents index and knowledge lookups;
- job folders (book/evaluation/analysis jobs, applications);
- the cluster inventory — which workers exist and what they advertise;
- the improvement loop's state and ledgers.

All of that lives in one **data folder** — see
[Storage and Data](Storage-and-Data.md).

## Models and routing

Every model Grove can use appears under a name in the chat option list.
Behind the name is one of four routes:

| Route | Runs where | Notes |
| --- | --- | --- |
| Native (`.grove` files in `models/`) | This machine | Tiny models Grove trains itself; fast on small boards |
| `ollama:<tag>` | This machine's Ollama | Large GGUF chat models |
| `cluster:<tag>` | An enrolled worker | The worker must advertise that exact tag |
| Local tools | This machine, no model | Status, memory, device actions |

Workers advertise only the model tags they were started with
(`--model` flags), so what a machine offers is always explicit. When a
`cluster:` model is requested, the coordinator dispatches to a ready
worker advertising the tag (preferring the one reporting the most free
memory). Small boards are protected by **profiles**: e.g. the Pi Zero W
profile refuses GGUF, Ollama and large weights outright, so a Zero W
worker can never be handed a job it cannot finish — it answers with a
reason instead.

## Profiles

A profile is Grove's built-in knowledge of a class of machine: how much
RAM to assume, which model kinds are allowed, how many HTTP requests to
run at once, when to release idle models. Profiles are selected
automatically from the hardware, and a few can be chosen by hand in
settings (`GROVE_PROFILE`). Startup tuning may also adjust performance
values (context size, benchmark repetitions) within safe bounds and
records what it changed; see
[Low-Power and Hardware](Low-Power-and-Hardware.md).

## Sessions and memory

Conversations have sessions; the assistant remembers recent exchanges
within a session and can look facts up in the documents index and packs
without retraining. Knowledge retrieval is separate from generation:
Grove first *finds* relevant passages, then a model (or the tools route)
works with them. That split is why a tiny native model can still answer
questions accurately from a big reference pack — and why it can show its
sources. See [Understanding AI](Understanding-AI.md#finding-before-answering-retrieval).

## Autonomy, bounded

Grove can work while nobody is watching: the improvement loop drafts
changes (code, configuration, plans), tests them, and applies only what
passes its checks. Idle autonomy needs a spare core and the operator's
permission, is pausable at any moment (paused always wins), and never
crosses the trust boundaries described in
[Workers and Clusters](Workers-and-Clusters.md#trust-boundaries).
Details: [Coding and REA](Coding-and-REA.md#the-improvement-loop).

## Preview mode

`python dashboard.py --preview` serves a disposable demo: separate
database and data folder, no peripherals, token + password login over
HTTPS, shared by everyone who signs in. It is for trying Grove without
touching a real installation — never for private data.
