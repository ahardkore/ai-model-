# Grove Wiki

Welcome. This wiki is the manual for Grove: how to set it up, how it
works, how to use it well, and — in plain words — the AI ideas behind it.

Grove is a local AI assistant that runs on your own hardware: one machine
or a small cluster of them, coordinated through one dashboard. New here?
Start with [Getting Started](Getting-Started.md). Curious about the
ideas first? [Understanding AI](Understanding-AI.md) explains the moving
parts without mathematics.

## Contents

- [Getting Started](Getting-Started.md) — install, first launch, dashboard tour
- [How Grove Works](How-Grove-Works.md) — coordinator, workers, profiles, model routing
- [Workers and Clusters](Workers-and-Clusters.md) — enrollment, adding machines, designating the main machine, moving Grove
- [Storage and Data](Storage-and-Data.md) — the data folder, central storage, backups, handovers
- [Models and Training](Models-and-Training.md) — model kinds, Ollama setup, training tiny native models
- [Knowledge and Packs](Knowledge-and-Packs.md) — the 50 reference collections, your documents, PDFs
- [Understanding AI](Understanding-AI.md) — tokens, context, training vs. inference, embeddings, hallucinations
- [Settings and Configuration](Settings-and-Configuration.md) — every dashboard setting, JSON files, preview mode
- [Coding and REA](Coding-and-REA.md) — code workspace, tests, the REA agent switch, the improvement loop
- [Low-Power and Hardware](Low-Power-and-Hardware.md) — small boards, profiles, voice/camera/LED, AI accelerators
- [Troubleshooting](Troubleshooting.md) — diagnostics, common failures, what to check first
- [Is Grove Sentient?](Is-Grove-Sentient.md) — an honest answer, and what would have to change
- [Glossary](Glossary.md)

Deeper technical references live in the repository's
[`docs/`](../docs) folder (for example
[CLUSTER.md](../docs/CLUSTER.md) and
[LOW_POWER.md](../docs/LOW_POWER.md)).

## Publishing these pages to GitHub's Wiki tab

The pages in this folder are the wiki source. They ship inside every
release archive, so they are readable offline, and they are reviewed
like code. To mirror them into the repository's GitHub Wiki (enable it
under **Settings → Features → Wikis** first), run:

```sh
sh wiki/publish-wiki.sh
```

The script clones the `.wiki` repository, copies the pages (adjusting
links for wiki rendering), commits, and pushes. Re-run it whenever the
pages change.
