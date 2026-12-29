# Glossary

| Term | Meaning in Grove |
| --- | --- |
| **Coordinator / main machine** | The machine running the dashboard people use; holds cluster state and the data folder. Designation lives in settings (`coordinator_machine`). |
| **Worker** | An enrolled machine that runs models/jobs for the coordinator and advertises model tags. |
| **Inventory** | `cluster.json`: workers, ids, URLs, and token *names* (never values). |
| **Tag** | A model name as advertised/routed, e.g. `llama3.1:8b` in `ollama:<tag>` / `cluster:<tag>`. |
| **Profile** | Built-in machine-class behaviour: allowed model kinds, memory assumptions, concurrency, idle settings. Zero W, laptop-class, etc. |
| **Native model** | A `.grove` file in `models/` run by Grove's own C++ decoder; includes models Grove trains itself. |
| **GGUF / Ollama model** | A quantized large model served by Ollama, locally or on a worker. |
| **Pack** | A bundled offline reference collection (50 stocked), catalogued in `packs/catalog.json`. |
| **Data folder (`data_root`)** | Where generated state lives: databases, applications, job folders, improvement state. Configurable; may be a mounted drive. |
| **Handover bundle** | Checksummed export (config + data folder) used to move an installation between machines (`grove_handover.py`). |
| **Context window** | All text a model can see at once; capped per machine class. |
| **Embedding** | Numeric meaning-coordinates for a text chunk; used to find relevant passages (retrieval). |
| **Inference / training** | Using a model to answer / teaching a model its weights. |
| **Autonomy loop** | The supervised daily-improvement runner: draft → test → keep/discard, with evidence and a pause that always wins. |
| **System tuning** | Startup audit that adjusts performance settings within safe bounds and logs what changed. |
| **Preview mode** | Disposable HTTPS demo (`--preview`): separate data, shared sessions, no peripherals. |
| **REA** | Optional external coding-agent CLI, enabled only via the dashboard administrator switch (pinned version, private install). |
| **Rollback snapshot** | Kept copy of pre-change state so an applied improvement can be undone. |
