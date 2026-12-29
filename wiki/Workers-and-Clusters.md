# Workers and Clusters

A Grove **cluster** is one coordinator (the main Grove machine) plus
enrolled **workers** — other machines that run models and jobs the
coordinator dispatches to. One machine alone is a cluster of one.

## Enrolling a worker

Enrollment is always explicit. A machine never joins on its own, and
the coordinator never probes unknown machines.

1. On the worker, install Grove and start its worker service with the
   model tags it should offer, for example:

   ```sh
   python cluster_worker.py --model llama3.1:8b --model qwen2.5-coder:7b
   ```

   The worker advertises only tags it was started with, and only on
   hardware its profile allows (a Pi Zero W worker only ever advertises
   small native models).

2. On the coordinator, add the worker to the cluster inventory
   (`cluster.json`), either from **Activity → Add worker** in the
   dashboard or with `python cluster_setup.py join`. The inventory
   holds each worker's id, label, address and the *name* of the
   environment variable holding its shared token — never the token
   itself. Up to 16 workers are supported.

3. Set the same token value in that environment variable on both
   machines. Requests are authenticated; a worker without the token
   cannot be dispatched to.

4. Ask for a `cluster:<tag>` model in chat. The coordinator picks a
   ready worker advertising that tag — most free memory wins — and the
   reply comes back through the dashboard like any other model.

Example inventory shape (`cluster.example.json` in the release):

```json
{
  "workers": [
    {"id": "gpu-box", "label": "GPU desktop",
     "url": "https://gpu-box.local:8091",
     "token_env": "GROVE_CLUSTER_TOKEN"},
    {"id": "pi-zero-1", "label": "Bedroom Zero W",
     "url": "https://pi-zero-1.local:8091",
     "token_env": "GROVE_CLUSTER_TOKEN"}
  ]
}
```

## Choosing the main machine

**Conversation settings → Main Grove machine** lists this machine plus
every enrolled worker (read from the inventory, so offline workers still
appear). Selecting one designates it as the main/coordinator machine —
the choice is stored as `coordinator_machine` in `settings.json`.

Designation alone does not move Grove: the worker API intentionally has
no remote administration. To actually move:

1. Start Grove on the designated machine.
2. Enroll the old main there as its worker (Activity → Add worker, or
   `cluster_setup.py join`).
3. Confirm the new main answers and sees the cluster.
4. Stop the old dashboard.

For a full move including all state, use the verified handover bundle
instead — see [Moving Grove](Storage-and-Data.md#moving-grove-to-another-machine).

## Trust boundaries

- Enrollment needs an operator on both machines and a shared token.
- The inventory stores token *names* only; token values live in the
  environment (or, for dashboard app settings, in the private
  `settings.json` — never share that file).
- Workers reject model tags they were not started with, and their
  hardware profile can refuse whole model kinds before any dispatch.
- Grove's autonomy loop works inside these boundaries: it may suggest
  enrolling a machine, but enrollment itself always waits for a person.

## Healthy cluster habits

- **Advertise narrowly.** A worker should offer only the tags it serves
  well; the `--model` list is the steering wheel.
- **One heavy worker is enough.** Duplicate tags are fine, but each
  duplicate holds the model in memory.
- **Mind the profiles.** If a worker never appears for a tag, check
  that its `--model` list contains the tag and its profile allows the
  model kind (see [Troubleshooting](Troubleshooting.md)).
- **Name machines by role** (`gpu-box`, `test-laptop`), not by IP.
