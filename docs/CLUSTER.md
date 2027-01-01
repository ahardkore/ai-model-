# Registered Grove worker agents

Grove can send **selected development tests/evaluations and coding-model inference**
to explicitly registered machines you own or administer, including Raspberry Pis.
This is job distribution, not pooled RAM or distributed tensor inference. A model
still has to fit on the single worker running it. It does not replicate itself,
scan a LAN, install workers, download models/images, or enroll unknown machines.

## Owner authority and machine impact

Worker APIs expose only `tests` and `inference`. There is **no remote shell,
reboot, deletion, storage/network configuration, package installation or deployment
job**. Those requests are rejected, including when a request claims to be approved.
A model cannot grant permission to itself. Explicit owner review is required for
any future administrative capability; this version deliberately does not implement
an approval token or an execution path for destructive administration. Perform
such work separately using your own machine-administration tools if appropriate.

The autonomous coder now asks for a concise public implementation/verification/
limitations plan before drafting. If the planning response flags possible harmful,
disruptive or uncertain consequential impact, the experiment records
`needs_permission` and stops before drafting. The flag is supplementary: a model
can miss risks, and passing tests are not evidence of harmlessness. Malformed
ordinary plans fall back to the established scoped drafting path. The fixed worker
API, no host execution of generated code, container restrictions, owner pauses
and manual deployment remain the enforceable boundaries—not a promise that an
AI can detect all damage or always interpret commands correctly.

Tests can consume resources and exercise the host kernel through Docker; Docker
is not perfect isolation. Inference runs an administrator-installed native Ollama
runtime/model and can consume substantial memory/CPU. Use disposable/noncritical
workers, keep them patched, and do not expose worker endpoints to the Internet.
No harmful host-administration action is made available by supplying permission
through a prompt, job field, or the owner-direction box.

## Enroll a worker manually

On each Pi, install Grove's supported runtime and Docker using your existing host
administration process. Preinstall a trusted local Python test image and any
model you want to expose through the worker's local Ollama service. Start Ollama
separately; workers do not install/start it or download anything.

Provide a unique random bearer token through `GROVE_WORKER_TOKEN` in the worker's
private service environment (at least 32 ASCII characters, no whitespace). Never
paste a real token/key into chat, source control, an inventory URL or a command-line
argument. Use a local secret manager or private environment file. Protect it with
owner-only permissions. Rotate enrollment credentials locally if exposed.

```sh
# Loopback-only protocol testing on one machine:
GROVE_CODE_TEST_IMAGE=your-preinstalled-python-image:tag \
  .venv/bin/python cluster_worker.py --model your-installed-model-tag

# LAN worker: use a certificate trusted by the coordinator and matching its DNS name.
GROVE_CODE_TEST_IMAGE=your-preinstalled-python-image:tag \
  .venv/bin/python cluster_worker.py --bind 0.0.0.0 --port 8091 \
  --cert /private/worker-cert.pem --key /private/worker-key.pem \
  --model your-installed-model-tag
```

These examples assume the token is already present in the private environment.
Only explicitly named `--model` tags are exposed. Repeat that argument for more
installed tags. No tags are exposed by default. TLS is mandatory for a nonloopback
listener. Worker request concurrency is bounded and only one job executes at a
time. Test jobs reuse the existing no-network, read-only, resource-limited Docker
runner with the worker owner's selected image. Remote callers cannot choose that
image or request an arbitrary test command. Inference uses the existing local
Ollama adapter and a fixed 4096-token context. Output defaults to 2048 tokens;
explicit requests may select 1–4096 tokens, subject to the model and context.
Select models appropriate to the Pi's memory; this is not an automatic model-fit proof.

### LAMQ workers (`--backend lamq`)

On a machine with Apple Silicon or an NVIDIA GPU, a worker can instead
forward inference jobs to a locally running
[LookAtMyQuant](https://github.com/ShinMegamiBoson/lookatmyquant)
`lamq serve` process, whose trellis-quantized models stream cold experts
from disk under a capped memory preset rather than holding the whole
checkpoint in RAM:

```sh
lamq serve shinmegamiboson/Gemma-4-26B-A4B-LookAtMyQuant-7.0GB --preset auto --port 8080 &
GROVE_CODE_TEST_IMAGE=your-preinstalled-python-image:tag \
  .venv/bin/python cluster_worker.py --backend lamq --model Gemma-4-26B-A4B-LookAtMyQuant-7.0GB
python3 cluster_setup.py worker --id mac-worker --host <this-host> --backend lamq \
  --model Gemma-4-26B-A4B-LookAtMyQuant-7.0GB   # guided equivalent; checks /v1/models first
```

Models are matched against the server's `/v1/models` list (basename
matches count, since LAMQ reports the basename unless started with
`--model-id`). The coordinator then uses them as `cluster:<tag>` and its
own RAM never holds the weights — the intended pairing is a Pi-class
coordinator with a Mac/NVIDIA LAMQ worker. The same server can also be
used directly, without enrollment, by configuring `lamq:<model>` or
`lamq:http://<worker-host>:8080/<model>`; see
[Models and Training](../wiki/Models-and-Training.md#chat-models-via-lookatmyquant-lamq).

Use a firewall/private trusted network in addition to verified TLS. The coordinator
uses normal certificate validation, optionally with a configured private CA. There
is no insecure-certificate option. Worker identities are the owner's inventory
entries; credentials identify access, not an autonomous network trust decision.

## Register the worker with the coordinator

Copy `cluster.example.json` to local ignored `cluster.json`, then edit the worker
id, HTTPS origin, CA path and **environment-variable name** for its token. A maximum
of 16 workers is supported. Example token mapping: the worker receives its secret
as `GROVE_WORKER_TOKEN`; the coordinator receives the same secret as
`GROVE_WORKER_TOKEN_PI1`. The actual secrets never belong in inventory JSON.

General chat, application planning/generation/repair/review, and coding/research
model paths can use `"Your model name": "cluster:installed-worker-tag"` in
`settings.json`'s `models` map. Select that name in the conversation model list.
These paths use the coordinator's `cluster.json` beside the app; optional
`cluster_inventory` and `cluster_state` settings can override the inventory and
dispatch ledger paths (relative paths resolve beside the app). The default ledger
is in `grove-data/improvement`. Only registered workers advertising the selected
tag are eligible; there is no local model fallback. General chat sends the current
message, up to eight recent question/answer pairs, and any selected profile or
retrieved grounding to that worker. Updated workers receive history as separate
conversation turns; older workers receive it as explicitly untrusted context in
the policy. The existing 32 KiB inference input limit includes that history.

## Choosing the main Grove machine

Conversation settings → JSON config files → **Main Grove machine** lists this
machine and every enrolled worker. The selected machine is the coordinator
(the dashboard); every other enrolled machine is a worker. The choice is
recorded in `settings.json` (`coordinator_machine`) and noted at startup.

Selecting another machine only designates it: Grove does not move itself (the
worker API deliberately has no remote administration). Start Grove on the
designated machine, enroll this machine as its worker there (Activity → Add
worker, or `cluster_setup.py join`), confirm chat/tests run there, then stop
this dashboard. Until the move is complete this dashboard keeps serving and
keeps dispatching to the same workers; to undo a designation, choose
**This machine** again and save.

Add a `cluster` section to `improvement.json` for daily improvement:

```json
{
  "inventory": "cluster.json",
  "tests": true,
  "model": "your-installed-model-tag"
}
```

The snippet is the value of `cluster`, not a replacement for the entire improvement
configuration. Inventory paths are relative to that configuration file. With both
options enabled the coordinator does not require its own Docker image or local
coding model. Omitting `model` keeps local model drafting; `tests: false` keeps local
tests. All execution is opt-in; there are no default remote machines.

Run a normal `daily_improvement.py` invocation after provisioning. The coordinator
queries only registered origins, chooses a ready worker advertising the requested
capability (preferring reported available memory), and pins **one worker for both
baseline and candidate tests**. Worker reports and timing can be inaccurate;
capability advertisements are not independent attestations. A failed job is not
automatically retried or sent elsewhere because completion may be uncertain.

For daily systemd scheduling, supply coordinator secrets through the private
`~/.config/grove/cluster.env` file, read by the user service. Do not commit that
file. The timer installer does not copy secret values into unit files. Reinstall
an older timer to pick up this EnvironmentFile setting. A systemd service for each
worker must be installed/managed explicitly by that machine's owner; the coordinator
does not manage remote services.
For the coordinator dashboard's own boot autostart and owner-run host commands,
see [HOST_ACTIONS.md](HOST_ACTIONS.md).

## Raspberry Pi Zero W workers (native, inference only)

A Pi Zero W cannot run Ollama or Docker, so it serves small `.grove` models through
Grove's native decoder instead. These workers answer inference jobs only; they never
run tests and expose no remote shell or administration.

On the Zero W, first install the edition, which builds the decoder and the models:

```sh
sh install-zero-w.sh          # builds ./grove and checks the models
python3 cluster_setup.py      # guided: detects the Zero W and picks a model that fits
```

The wizard enables a user service that runs `cluster_worker.py --backend native --no-tests`
with the Zero W memory caps (`MemoryHigh=320M`, `MemoryMax=384M`) and `GROVE_PROFILE=zero`.
Without a built decoder or a fitting model it stops and says what to run. Non-interactive:

```sh
python3 cluster_setup.py worker --id pi-zero --host pi-zero.local --model Grove-Lite-Q4-v0.4
```

Then join the private file on the main Grove exactly as for any worker
(`python3 cluster_setup.py join <file> --configure improvement.json --model Grove-Lite-Q4-v0.4`,
or Activity → Add worker). Chat with that worker's tag, for example `cluster:Grove-Lite-Q4-v0.4`.

The setup wizard runs a short decoder check on the board before it enrolls anything, and
prints how long 8 characters took. Use that number to judge the board, not a guess.

How it behaves:

- **Output:** replies are capped at 256 characters and only the first line is returned, the
  same as the board's own chat. The worker advertises that cap, and the coordinator asks for no
  more than it. A reply that hits the cap is cut back to its last complete sentence, so it never
  ends mid-word.
- **Memory:** the decoder is released after 60 s idle (`GROVE_MODEL_IDLE_SECONDS`) and
  reloaded on the next request. Only one model is resident at a time.
- **Time:** the decoder gives up after 200 s, inside the coordinator's 240 s job deadline, so
  a slow reply shows up as a clear failure rather than an unknown job that blocks the queue.
- **Failures:** the reason is written to the service journal as an error class only
  (`journalctl --user -u grove-worker-<id>`), never the prompt or source text.

**Switching a Zero W between worker and local Grove.** One board runs one of the two at a
time, so the 512 MB is never shared:

```sh
python3 cluster_setup.py mode worker    # stop the dashboard, enable and start the worker
python3 cluster_setup.py mode local     # stop the worker, enable and start the dashboard
python3 cluster_setup.py mode           # show what is running and what starts at boot
python3 cluster_setup.py mode worker --dry-run   # print the systemctl steps only
```

Each switch also disables the side it stops, so the chosen mode survives a reboot.

The setup wizard estimates a full reply from an on-board decoder check. A board whose
full reply would exceed the worker's time limit is flagged, and enrolling it needs an
explicit "yes".

Limits, stated plainly: one job at a time per board; each request runs on one board, so two
boards give two parallel answers, not a bigger model; models must be in `models/` and be the
small `.grove` files the Zero W profile allows. The worker uses the same prompt format as the
board's own chat. Check your first replies on the board itself: the bundled models are tiny and
not chat-tuned (see `docs/PI_ZERO_W.md`).

## Where files live: central storage on one machine

The coordinator's generated state — applications, documents index, job
folders, chat routing, improvement state, the worker dispatch ledger —
lives under one data folder (default `grove-data` beside the program).
Point it at a hard drive on another machine (for example the GPU desktop)
by mounting that drive on the coordinator (NFS preferred) and setting
**Data folder** in Conversation settings → JSON config files (or
`data_root` in `settings.json`, or `GROVE_DATA_ROOT` in the launch
environment), then restarting Grove. The daily-improvement timer and
`grove_doctor.py` honor the same setting.

Machines keep only what must be local:

- the program and its private config (`settings.json`, token env names);
- models (each worker loads its own; nothing is served from the share);
- the shipped reference packs (read-only data in the program folder);
- each worker's small local state (job ledger, pause files, test image).

Caveats, plainly: the mount must be present when Grove starts (automount
with retry, or start the service only after the mount); SQLite databases
live under the data folder, so prefer NFS over SMB and a wired LAN; and
exactly one coordinator may use a data folder — never point two dashboards
at the same folder, and workers never mount it. Back up the drive like any
other single copy. Existing installs keep their databases beside the program
(`assistant.db`, `knowledge.db`, `packs.db`, and the cluster ledger under
`grove-data/improvement`); new installs put them in the data folder.

## Moving Grove to another machine

Grove does not migrate while it is running — a live dashboard holds open
SQLite databases, listeners and in-flight jobs, and copying state from
underneath it risks corruption. The supported move is a short **cold
handover**, made simple by the data folder: stop, bundle, verify, restore,
start.

On the old main machine (dashboard stopped):

```sh
python grove_handover.py export ../grove-handover-bundle
```

The bundle holds the program configuration files
(`settings.json`, `improvement.json`, `commands.json`, `cluster.json`)
and a copy of the whole data folder, every file checksummed in
`manifest.json`. Secret values in the settings `environment` section
(`GROVE_PREVIEW_TOKEN`, `GROVE_BRAVE_SEARCH_KEY`) are redacted in the
bundle — re-enter them after the move; the bundle is safe to carry on a
USB drive. Transient lock files and rollback snapshots are skipped.

On the new machine: install Grove, copy the bundle across, check it,
install it, then start:

```sh
python grove_handover.py verify ../grove-handover-bundle
python grove_handover.py restore ../grove-handover-bundle
python dashboard.py
```

Restore refuses a non-empty target data folder or a bundle that fails
verification unless `--force` is passed, keeps any replaced configuration
as `<name>.pre-handover`, and clears the main-machine designation so the
new machine is main. Afterwards, enroll the old machine as a worker if it
stays in the cluster.

This is also the growth path in reverse: add machines by enrollment,
designate a new main, and move state with a handover when the old main
retires or fails. What Grove deliberately does **not** do is move or
enroll itself automatically — enrollment crosses a trust boundary (a
machine holding a cluster token can run models and jobs), so it always
needs an operator's explicit action.

## Pause, inspect, and limits

Coordinator Pause stops **new dispatch at checkpoints**, not an already-running
remote job. Workers also have independent local owner-control files:

```sh
.venv/bin/python daily_improvement.py --state grove-data/worker --pause
.venv/bin/python daily_improvement.py --state grove-data/worker --resume
```

A worker pause prevents new jobs, not immediate cancellation. Stop the worker
service/container through normal local administration for urgent interruption.
The coordinator and worker are separately controlled: resuming one does not resume
the other. Deployment always remains manual.

Activity records public coding plans, worker dispatch, worker IDs for test results,
commands/output and review state. It never records bearer tokens or private model
deliberation. Selected source/test files and prompts are sent to workers; general
chat also sends bounded recent conversation and any grounding supplied to the model.
Those machines and their administrators must be trusted with that content.

Known limits: no persistent remote job queue, mid-job cancellation, multi-Pi
model sharding, automatic worker provisioning,
model training, automatic deployment, or administrative approval executor. The
new protocol has local loopback tests with fake inference/test callbacks. Real
Docker, TLS certificate deployment, ARM hardware, multi-host reliability and model
quality must be validated on your cluster. More machines do not by themselves
make a small coding model reason better.

## Easier owner-run setup (recommended)

`cluster_setup.py` automates identity creation, a per-worker TLS certificate,
private random token, systemd user service, and coordinator registration. This
still requires one owner-run setup command on each chosen worker: it does not
scan for Pis, log into them, or propagate itself without enrollment.

### 1. Prepare a small worker source bundle

On the coordinator:

```sh
.venv/bin/python cluster_setup.py bundle grove-worker.zip
```

This ZIP contains only the selected Python worker/setup source files, **not**
your model weights, databases, settings, credentials or conversations. Transfer
it to each chosen Pi using your existing trusted file-transfer method, unpack
it into a persistent directory, and run commands from there. You may instead
use an existing Grove checkout. Moving that directory later requires updating
the generated service paths.

Prerequisites: Python 3.10+, OpenSSL supporting `req -addext`, and a working
systemd user manager. For test jobs, separately provision Docker and a trusted
local Python test image. For inference, separately provision and start Ollama
with a model that fits the worker. Setup performs no package/image/model downloads
and does not grant Docker access or enable user lingering. Check tool presence:

```sh
python3 cluster_setup.py doctor
```

### 2. Run setup on the chosen Pi

```sh
python3 cluster_setup.py worker --id pi-one --host pi-one.local \
  --model your-installed-model-tag --test-image your-preinstalled-python-image:tag
```

Choose a DNS name/IP the coordinator can actually reach. `--host` becomes the
certificate's subject alternative name and the registered HTTPS origin. Setup
creates a one-year, worker-specific self-signed certificate, then installs/enables
`grove-worker-pi-one.service` as the current user. No sudo or host networking changes
are performed. DNS, firewall rules, certificate renewal, Docker permissions and
Ollama readiness remain host administration responsibilities. Self-signed here means
**explicit per-worker trust imported during enrollment**, not disabled TLS validation.

Use `--prepare-only` to write private files without enabling any service. Repeating
the same identity/address reuses credentials rather than rotating them silently.
An existing active service is not forcibly restarted; changed model/image options
require an explicit owner restart. Address changes, partial identities, changed
certificates or changed credentials require inspection/explicit retirement rather
than automatic replacement. Do not run setup as root merely to bypass permissions.

Setup prints the location of a private `join.json` file, not its contents. It
contains an access credential. Transfer it securely to the coordinator; never
paste it into chat, attach it to an issue, or commit it. Only enroll artifacts
from machines whose identity and ownership you have verified.

### 3. Import and optionally configure development routing

On the coordinator:

```sh
.venv/bin/python cluster_setup.py join /private/path/to/pi-one-join.json \
  --configure improvement.json --model your-installed-model-tag --tests
```

This registers the explicit origin, stores its public certificate as a trusted
worker CA and saves the token to owner-only `~/.config/grove/cluster.env`. The
inventory contains an environment-variable name, not the token. Interactive
coordinator runs now read this private credential store as data (never source it
as executable shell code); an explicit process environment value takes precedence.
Daily services already read that same environment file. Existing tasks and other
improvement settings are preserved. Omit `--configure` to enroll without changing
routing. `--model` and `--tests` require `--configure`.

Joining does not start remote work, enable the daily timer, approve deployment,
install anything remotely or replace an existing conflicting identity. Enrollment
and plan configuration are separate publications: if plan configuration fails after
a successful enrollment, the worker remains enrolled; fix the plan and rerun the
same command. Reimporting an unchanged enrollment is idempotent.

Enable/test the existing daily workflow only when ready. Check worker startup
locally with `systemctl --user status grove-worker-pi-one.service`. Inference/test
jobs and resource choices remain bounded by the existing cluster APIs and owner
pause controls. Real Pi startup, systemd activation and network configuration still
need host validation; local tests now additionally verify generated-certificate
HTTPS communication with a synthetic worker on loopback.

## Simplest workflow: Activity + guided worker setup

You no longer need to remember the worker flags or edit inventory/routing JSON:

1. On the main Grove, open **Activity → Add a machine → guided setup**. Enter the
   worker name, reachable DNS name/IP, TCP port, backend, and optional preinstalled
   model/test image. Click **Create worker setup file** and save the self-extracting
   setup file it downloads (`grove-worker-<id>.sh`).
2. Copy that file to the Pi's Home folder (a USB stick works), open the Pi's
   **Terminal** (`Ctrl`+`Alt`+`T` on Raspberry Pi OS), and paste the single line
   shown in Grove: **`cd ~ && sh grove-worker-<id>.sh`**. That is the only command
   to run. It copies the worker files into `~/grove-worker-<id>` and runs setup
   with exactly the options chosen in Grove — no flags, no script editing, and no
   Python command to type. To write identity files without starting the service,
   run `cd ~/grove-worker-<id> && sh setup-worker.sh --prepare-only`. The setup
   file contains no credentials and downloads/installs nothing; the Pi still needs
   Python 3.10+, OpenSSL, and a systemd user session, plus the preinstalled model,
   test image and backend it was configured for.
3. To configure a worker by hand instead, expand **Advanced** and download the
   generic source-only package, then run **`python3 cluster_setup.py`** with no
   flags. The wizard explains the changes and asks before enabling the worker
   service; answering no makes no setup changes.
4. Securely transfer its private join file back to the main Grove. In **Activity**,
   select that file or paste its contents into the enrollment box, verify the
   displayed worker name/address, optionally select its configured inference model
   and/or tests, then click **Add this worker**. Pasting is only for your own local
   Grove; never paste a join file into chat.

The browser previews only public metadata; credentials/certificates are not shown,
placed in conversation history, or sent to a model. The authenticated local
backend validates the private enrollment using the same enrollment implementation
as the CLI and stores credentials privately. The form clears the uploaded artifact
after confirmed success. Use a trusted browser connection: enrollment transmits a
credential to your main Grove, so a network dashboard needs HTTPS supplied by its
trusted proxy as documented in README. Shared preview blocks both the guided setup
package and enrollment. No worker artifacts or credentials should be sent through
chat.

Capability choices come from the owner's setup artifact and are configuration,
not a health check: Docker image/model availability and reachability are still
checked by actual jobs. Legacy join files without public model/test metadata can
be enrolled with existing routing unchanged; rerun setup on that worker or use
the explicit CLI to configure its capabilities. Local prerequisites and network
access still need provisioning. This does not install system packages, scan for
machines, start a remote job or enable the daily timer automatically.

Dashboard enrollment configures the standard checkout's `cluster.json` and
`improvement.json`. Custom plan/inventory locations should continue using CLI
options. Enrollment may persist if a later plan publication fails; retrying the
same identity is idempotent, while changed identities still require explicit
retirement/rotation. Real worker service activation and Raspberry Pi deployment
remain host-validation tasks even though local protocol/TLS tests pass.

## Network discovery and diagnostics

Open **Network** in the dashboard header (or expand **Network & workers** inside
Activity). **Check registered workers** contacts only enrolled origins and reports
reachable/busy/paused state, certificate/authentication/connection problems,
available model tags, test-runner readiness, CPU count and memory. Checks are
manual, do not launch jobs, and remain available while owner pause is active.
Results are time-stamped snapshots, not continuous health guarantees. Failed
refreshes leave previous results explicitly labelled as potentially stale.

**Scan this range** is a new, explicitly authorized discovery operation. Enter a
private IPv4 CIDR of at most 256 total addresses, choose one TCP port (8091 by
default), and confirm you own/administer and authorize scanning the range. The
backend supports RFC1918 ranges and loopback only, with at most 16 concurrent
connections, a short per-address timeout, and one network operation at a time.
There is no scheduled/background discovery, arbitrary public-network scan,
vulnerability scan, port-range scan, router configuration or remote execution.

Discovery opens/closes a TCP connection; it sends **no application requests or
credentials** to candidates. An open port proves only that a TCP listener accepted
a connection—not that it is Grove, safe, trusted, reachable from another host,
or authorized to join. Closed/filtered ports do not prove a machine is offline.
A connection can still appear in the target service's logs. Enroll a candidate
through the existing private join-file process before authenticated health checks
or jobs. No discovered address is automatically registered or given a token.

Both discovery and registered diagnostics require local authenticated dashboard
access and are disabled in shared preview. Use a trusted HTTPS proxy for network
access to the dashboard. Only scan networks you actually administer; the software
cannot verify legal ownership from an address range. Registered diagnostics send
credentials only to the origin configured by the owner and retain TLS validation.
TLS and authentication errors are separated from timeouts/offline/protocol errors
without exposing tokens, private source, certificate contents or remote error bodies.
Capability/resource fields are worker-reported, not independent attestations.
