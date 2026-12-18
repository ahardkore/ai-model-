# Pi AI starter

Three independent offline CLI modes, not a newly trained multimodal network. Use 64-bit Raspberry Pi OS. Each invocation loads just one component and reports elapsed time on stderr. For sustained use, keep models resident rather than repeatedly launching the CLI.

## Commands — standard Python only

```sh
python3 pi_ai.py command 'please turn off the lights'
```

Edit commands.json to teach new examples without retraining. Nearest-example cosine similarity uses words and adjacent word pairs. No overlap returns unknown; partial matches can be wrong. This prints labels only, never executes commands.

## Optional backends

Use Python 3.11 on ARM64 with venv, build-essential and cmake installed. Install only the packages for the modes you need.

```sh
python3 -m venv .venv
. .venv/bin/activate
# Chat
pip install llama-cpp-python
python pi_ai.py chat 'Why is the sky blue?' --model assistant.gguf
# Images
pip install 'numpy<2' pillow tflite-runtime
python pi_ai.py image photo.jpg --model classifier.tflite --labels labels.txt
```

Supply weights separately. For Pi 4/5 try Qwen2.5-0.5B-Instruct Q4_K_M GGUF with embedded chat template. Chat defaults to single-turn; add `--policy rules.txt` for your own system prompt if supported. A prompt does not erase behavior learned in training. On low-memory boards start with commands only.

For photos use a quantized MobileNet classifier expecting raw RGB bytes (NHWC, center crop), with one output vector and matching labels in index order, one per line. No object localization or camera capture.

## Train your own intent model

```sh
python3 train.py commands.json intents.json
python3 pi_ai.py command 'please switch off the lights' --model intents.json
python3 -m unittest
```

Training needs only Python's standard library. Add labeled phrases in commands.json and choose a new output filename each time (existing files are protected). The trainer fits multinomial naive Bayes with uniform class priors and add-one smoothing over words and adjacent word pairs. The runtime ignores unseen features and returns unknown for ties or no known features. Shared words alone can still produce a wrong prediction. Evaluate with separate examples representative of your own speech before relying on it. This model predicts labels only; it doesn't train chat or vision.

## Train a tiny text generator from scratch

In the virtual environment:

```sh
pip install 'numpy<2'
python tiny.py example.txt demo.npz --steps 1500 --width 32 --context 32
python pi_ai.py complete 'User: Hello' --model demo.npz
python -m unittest
```

This is separate from GGUF chat. A single causal attention head and feed-forward layer learn next-character prediction with Adam. Replace example.txt with your own UTF-8 corpus and use a fresh output filename. The NPZ stores float32 inference weights and the character vocabulary, not optimizer state. Prompts must use known characters. Completion samples 120 tokens, using the last context window. Attention memory grows quadratically with context. The example is deliberately small enough to memorize; it demonstrates training, not general question answering. Avoid private training data because completions can repeat it verbatim.

### Multi-head attention and compact storage

```sh
python tiny.py example.txt compact.npz --heads 4 --int8
python pi_ai.py complete 'User: Hello' --model compact.npz
```

`--heads` defaults to 1 and must divide `--width`. More heads split the same embedding width but increase attention score memory in proportion to head count. Older archives without head metadata use one head. `--int8` rounds each trained weight matrix using its own symmetric scale. This saves disk space only: loading restores float32 arrays, not integer inference. Omit the flag to preserve full precision.

### Continue training

```sh
python tiny.py example.txt first.npz --steps 500 --checkpoint state.npz
python tiny.py example.txt next.npz --steps 250 --checkpoint state.npz --resume
```

Steps are additional (750 total here). Keep corpus, width, context and heads unchanged. Use a fresh inference output each time. Every 500 steps and at completion, the checkpoint is atomically replaced with full precision weights, Adam moments, step and random state, even with `--int8`. Resume from the checkpoint, not the inference output.

### Optional GGUF chat history

```sh
python pi_ai.py chat 'My project is called Finch.' --model assistant.gguf --memory chat.db --session workshop
python pi_ai.py chat 'What is my project called?' --model assistant.gguf --memory chat.db --session workshop
```

Add `--policy style.txt` on each invocation for your own system prompt. SQLite retains all completed turns in plaintext until deleted. Keep the file private. Remove the database when idle to discard all sessions. Only the newest six pairs that fit an estimated token budget are included, newest prioritized. Use different session names for separate conversations. This is context replay, not model training, and does not affect tiny.py completion.

### Measure performance on the Pi

```sh
python pi_ai.py hardware
OPENBLAS_NUM_THREADS=1 python pi_ai.py benchmark Hello --model compact.npz --length 1000
python pi_ai.py interactive --model compact.npz --length 80
```

Hardware suggestions use available Linux RAM, not measured throughput. Benchmark uses greedy token decoding, measures import plus model load separately from generation, and reports process peak RSS in KiB on Linux. Compare thread settings on the same device. Interactive mode accepts one independent prompt per line until EOF (Ctrl-D), keeping weights resident. Both modes use tiny.py archives only. The single-layer decoder computes just the final query and caches keys and values until the window slides; absolute positions then require rebuilding them. Attention scores use linear rather than quadratic space during decoding.

## Language experiments

```sh
python tiny.py example.txt stacked.npz --heads 2 --layers 2 --merges 8 --int8
python pi_ai.py complete Hello --model stacked.npz --temperature .7 --top-k 10 --top-p .9 --length 40
```

The corpus may also be a directory of UTF-8 `.txt` files, loaded recursively in sorted order into RAM. `--merges` learns up to that many repeated adjacent token merges over characters (not raw bytes). Keep merges and layers unchanged on resume. `--validation separate.txt` reports final pre-quantization mean next-token loss on separate text with known characters. Compare losses only with the same tokenizer. Stacked models normalize inputs per block and cache each layer until the window slides. Intermediate layers require quadratic attention space during full window rebuilds. Length and benchmark throughput count tokens, not characters. Temperature zero is greedy. For GGUF personality profiles use `--policy` with different text files.

## Offline voice and still camera (optional, Raspberry Pi OS Bookworm)

Install `alsa-utils`, `espeak-ng` and `rpicam-apps` with apt as needed. For microphone input install `pip install vosk` in the environment and unpack a compatible Vosk language model locally. Configure ALSA default capture for 16 kHz mono PCM and default playback. Camera classification needs the image backend, weights and labels described above.

```sh
python pi_ai.py command --listen ./vosk-model --seconds 4 --speak
python pi_ai.py chat --listen ./vosk-model --model assistant.gguf --speak --policy style.txt
python pi_ai.py camera --model classifier.tflite --labels labels.txt --speak
```

`--listen` replaces typed input for one command, chat or completion. Recording starts immediately for 1–30 seconds; audio stays in memory. Chat transcripts persist only if memory is enabled. Camera captures one temporary JPEG and deletes it after classification. No continuous monitoring. `--speak` uses eSpeak NG for these one-shot modes and image labels. Device tests mock external programs and models; verify physical peripherals separately.

## Grove assistant and dashboard

From the repository root on Pi OS with python3-venv installed, run `./install.sh` (needs internet for pip), then `.venv/bin/python dashboard.py`. Open http://127.0.0.1:8080 on the Pi. Alternatively `./install.sh --service` enables a systemd user service at login; stop with `systemctl --user disable --now grove.service`. Keep it loopback-only: no authentication, shared plaintext assistant.db. Do not expose to a network. `--preview` is for disposable demos, with separate preview.db and no peripherals. Do not enter personal data there.

Edit settings.json and restart. Add named paths to `models`, e.g. `{"Tiny":"compact.npz","Chat":"assistant.gguf"}`. Only configured files appear. Profiles supply a GGUF system prompt or a tiny model prefix (can be truncated by context). The tiny model needs known input characters. The last six pairs are replayed per session. Try `recall`, `current time`, or a keyword from `knowledge`. Local tools needs no weights. To monitor training, run `.venv/bin/python -u tiny.py example.txt new.npz > training.log` separately. Dashboard shows the latest log line, not a job scheduler.

Terminal: `.venv/bin/python assistant.py --model Tiny --session default` after configuring Tiny; `/exit` quits. Set `vosk` to a model directory, `speaker` to true, `camera` to a TFLite path and `labels` to its labels file to enable corresponding controls. See optional dependencies above. `--wake 'hey grove'` in assistant.py continuously records five-second chunks and requires that spoken prefix plus command in the same chunk; Ctrl-C stops. Not an always-on low-power detector. Say “hey grove camera” for a single classification. For an optional resistor-protected LED only, install gpiozero with an appropriate Pi backend and set `led_pin` to its BCM number. Only normalized “lights on” and “lights off” trigger output. Leave null to disable. Hardware settings are shared by local sessions.

### Teach and retrieve without retraining

In Grove or the terminal, enter `/teach project name = Finch`, then `project name`. Questions match exactly ignoring case. Repeat `/teach` to replace a fact. `/forget project name` removes the lookup but not earlier chat messages; Clear memory removes both for this session. These are plaintext session records, not model updates.

For local document search, place trusted UTF-8 `.md` or `.txt` files in a dedicated folder and run `python knowledge.py documents/` from the project root. Requires SQLite FTS5. Re-run after changes to replace the index. Use `/search battery wiring` in chat to retrieve up to three ranked passages with filenames. This matches words, not semantic embeddings. The shared `knowledge.db` stores document text separately from chat; clearing a session does not delete the index. The preview searches its own shared studio uploads, not the local CLI index.

## Model studio

Launch dashboard.py and open **Model studio**. Paste training data or load one UTF-8 file; empty input uses example.txt. New run replaces the working checkpoint, not exported models. Resume adds steps using the saved corpus and dimensions. Stop terminates the worker; only steps through the last checkpoint (every 500 steps and at completion) are recoverable. The loss plot shows sampled training loss, not held-out accuracy. Select a completed version and Use model to switch back, or Export NPZ to download its INT8 archive. Keep the server running until the version appears. Files live under grove-data/; back up this directory before moving devices. Saved profiles are dashboard-specific. Dashboard uploads accept requests up to 16 MiB; start small since training is in RAM.

Index file imports a .txt or .md into the shared dashboard library, replacing a document of the same name. Ordinary questions with matching keywords can now return ranked verbatim extracts with filenames before falling back to generation. `/search` retrieves longer passages. This is lexical retrieval, not semantic synthesis. The dashboard also reads the existing CLI index. Chat history clearing does not erase documents, training files or profiles. The preview uses separate shared preview-data/ storage, 8 KiB requests, fixed example dimensions and up to 2,000 steps per run; use sample data only.

## Experimental training and native projections (CLI)

```sh
python tiny.py example.txt modern.npz --modern --heads 4 --layers 2 --clip 1 --warmup 100 --int8
g++ -std=c++17 -O3 -fPIC -shared native.cpp -o grove.so
python -m unittest
OPENBLAS_NUM_THREADS=1 python pi_ai.py benchmark Hello --length 500 --model modern.npz
OPENBLAS_NUM_THREADS=1 python pi_ai.py benchmark Hello --length 500 --model modern.npz --native
```

`--modern` switches every block to gain-free RMS normalization and SwiGLU. `--clip` caps the global gradient norm; `--warmup` linearly ramps the learning rate to 0.003 over this many steps. Repeat these settings on resume. Older exports and default training retain the original architecture.

Build on the target device. Native mode in `complete`, `benchmark` and `interactive` uses the shared C++ kernel for INT8 projection weights, quantizing activations per row with int32 accumulation; embeddings, attention and caches remain float32. This can change predictions. ARM NEON is selected at compile time where available. Python calls into the library per projection and this can be slower than NumPy, particularly on small models. Compare repeated runs on your device before using it. Default inference remains NumPy. No ARM benchmark yet.

### Rotary embeddings and grouped-query attention

```sh
python tiny.py example.txt rotary.npz --modern --rope --width 32 --heads 4 --kv-heads 1 --layers 2 --context 64 --int8
g++ -std=c++17 -O3 -fPIC -shared native.cpp -o grove.so
python pi_ai.py benchmark Hello --model rotary.npz --native
```

Rebuild the shared library after updating: native mode now includes C++ causal attention, with one temporary float score row rather than a full attention matrix. The rest of decoding still uses Python. RoPE rotates query/key channel pairs, requiring even width per head. `--kv-heads` must divide `--heads` and defaults to the same number. One KV head for four queries uses one quarter of the KV buffer, not one quarter of total RAM. Repeat architecture flags on resume. These are CLI training options; inference detects them from the archive. Existing learned-position archives remain supported. Sliding past the context still rebuilds the cache so deeper layers cannot retain information from discarded tokens. Training still uses a full attention matrix; test larger contexts incrementally.

## Standalone decoder (64-bit little-endian Linux)

```sh
# Build on the target Pi; the binary does not require Python or grove.so.
g++ -O3 -std=c++17 grove.cpp native.cpp -o grove
# Convert once on a machine with NumPy, or select Native in Model studio.
python convert.py rotary.npz rotary.grove
./grove rotary.grove 'Hello' 120 0
```

Arguments: model, nonempty prompt, optional token count and temperature (zero for greedy). Output includes the prompt. Use your own trusted Grove exports. GROVE001 stores a UTF-8 vocabulary and BPE pairs, float embeddings, and transposed INT8 projections with per-matrix scales. Float NPZ weights are quantized during conversion. It supports learned positions or RoPE, grouped keys/values and both feed-forward types. It does not run GGUF, train, or read chat history. Copy only the .grove model to the Pi and compile the executable there. Cache rebuilds after the window fills can dominate longer generations.

Local Model studio offers Nano, Micro, Lite and Standard architecture presets and custom KV heads, rotary and RMS/SwiGLU switches. Resume uses saved architecture. Estimates assume the requested context and maximum requested vocabulary; actual dimensions can be smaller after training. KV and attention figures are components, not total process memory. The hosted preview still trains fixed example dimensions.

## Deploy the resident worker

On 64-bit Raspberry Pi OS install `build-essential` and `python3-venv`, then run `./install.sh` from the checkout. This now builds `grove` and `grove.so` when g++ is installed. Copy trusted `.grove` archives into `models/` before starting `dashboard.py` or `assistant.py`. Files are discovered on startup, e.g. `models/finch.grove` becomes `Native · finch`. Restart an existing service after updating: `systemctl --user restart grove`. The assistant sends independent prompts (including session context) to one resident C++ process, with greedy 64-token completions. Switching inference models releases the previous native worker. `--worker` is reserved for framed binary communication, not an interactive terminal. Use `python3 benchmark_native.py models/finch.grove Hello` to report startup time and five warm requests. The hosted preview doesn't scan local models.

## Prepare and evaluate a dataset

```sh
python3 prepare.py raw-documents/ split/ --percent 10
.venv/bin/python tiny.py split/train.txt evaluated.npz --validation split/validation.txt --steps 1500 --int8
```

Use a fresh output directory outside the source. Each `.txt`/`.md` paragraph separated by a blank line is one record. Each `.jsonl` row is a pair like `{"user":"Hello","assistant":"Hi"}`. Exact duplicate records are removed. A deterministic split keeps all held-out characters in training where possible, so the fraction can be smaller than requested. Review the split for related passages or near-duplicates; the script doesn't detect them. Both files can be loaded separately in Model studio. Validation uses the training tokenizer and needs at least two encoded tokens. The graph samples training-window loss before the update and held-out mean token loss after the update at step 1, every 500 steps and the final step. Validation doesn't update weights. Resume reuses the studio's saved validation file. Compare only runs with matching validation data, tokenizer and context.

## Incremental learning (CLI, Python 3.11+)

```sh
# Optional: export only current /teach entries from one session into your raw dataset.
python3 feedback.py default raw-documents/corrections.jsonl
python3 prepare.py raw-documents/ updated-split/
.venv/bin/python tiny.py updated-split/train.txt updated.npz --base original.npz \
  --validation updated-split/validation.txt --best best.npz --checkpoint tuning.npz \
  --learning-rate 0.0003 --clip 1 --steps 1500
.venv/bin/python compare.py updated-split/validation.txt updated.npz best.npz
```

`--base` takes a Grove inference NPZ, not an optimizer checkpoint or `.grove` binary. It inherits the architecture, context and merge rules instead of building a new model. New characters get new input/output vectors. Existing merges and trained rows are remapped, not relearned. Prefer a float export over an INT8 base. Starting a new corpus resets Adam. To resume the same tuning job repeat the base, corpus and settings with `--resume` and a fresh output name. `--best` needs a fresh path per invocation and saves full-precision inference weights at the lowest sampled validation loss of that invocation; it isn't a resumable checkpoint. Mix representative older data into new training to reduce forgetting. Evaluate on independent, preferably fixed references not used in any training stage. `compare.py` ranks by bits per UTF-8 byte after the first token, lower is better. All models need to recognize the reference characters. Use the same tokenizer and context for directly comparable losses.

## Native performance experiments

```sh
g++ -std=c++17 -O3 -fopenmp grove.cpp native.cpp -o grove
python3 benchmark_native.py models/finch.grove Hello --threads 1 2 4 --length 128
```

The updated installer enables OpenMP in the executable. Without `-fopenmp` it remains single threaded. Projections of at least 262,144 weights can use multiple threads; smaller ones avoid parallel work. Set `OMP_NUM_THREADS` for regular use. INT8 projection bytes are read directly from a read-only file mapping. Do not truncate or edit files while mapped: install a new version under a new name or use atomic replacement and restart the worker. Embeddings and KV buffers still occupy RAM. Window rebuilds skip unused last-layer queries but still recompute deeper context. Reports show peak worker RSS, thermal-zone temperature and available Linux hwmon power readings before and after the requests. Missing sensors give null or empty data. These are snapshots of individual sensors, not measured total-device energy.

## Learning studio and project tools

In Model studio, choose an existing Run under **Start from** to fine-tune it. Base architecture is inherited; the default tuning rate is 0.0003. **Append session corrections** copies `/teach` entries into the editable corpus, not the entire chat. Review the text before training. These copies and trained exports are separate from session memory. Starting a new job resets the working checkpoint. Resume continues that checkpoint instead of using the editor. With validation, successful jobs publish a final INT8 export and a full precision `-best` export. Select a version to see the base, rate and steps, and use **Compare two versions** with the validation file to rank by bits per byte. Comparison is synchronous. **Use model** switches the current chat; it does not change the startup default.

Enter `/tools` in the assistant to list project commands. Examples:

```text
/calc (12 + 8) * 3
/plan order components | assemble prototype | test cooling
/tasks
/done 1
/note wiring = GPIO 17 controls the status LED
/read wiring
/remind 2027-01-01 10:00 check temperature
/agenda
/activity
/device
/tool {"name":"calc","argument":"2**8"}
```

Tools execute explicit commands, not generated instructions. Arithmetic uses floating point; plans are ordered lists of steps you supply. Reminders use device local time and appear on the open dashboard until completed; there are no background push notifications. Notes, tasks, reminders and activity are session-scoped SQLite records cleared by Clear memory. The optional `tools` list in settings.json selects which of the new commands are registered (names without `/`); omission registers all. `/device` reads the local hardware report. Camera and LED configuration remain independent.

## Natural language routing

Try “calculate seven times five and list tasks”, “remember that my fan uses GPIO 17”, “what does my fan use?”, “plan to buy parts then assemble”, “complete task one” and “remind me tomorrow at noon to check the battery”. If you omit the time, reply with “in ten minutes” or “at 3 pm” on the next turn. Times use the device clock and minute precision. Parsing uses English patterns, small spoken numbers (zero–twenty) and similarity matching for read-only requests. It isn't general natural language planning. Add lower-case `aliases` mapping exact phrases to slash commands or add `intent_examples` for `tasks`, `agenda`, `activity`, `device` or `tools` in settings.json, then restart. Explicit commands still work.

## Headless voice service (optional)

On the Pi install `alsa-utils` and `espeak-ng`, set `vosk` to an unpacked local Vosk model directory and set `speaker` true for spoken output. Run `./install.sh`, `.venv/bin/python -m pip install vosk`, then `.venv/bin/python voice_service.py` to test in the foreground. Alternatively `./install.sh --voice-service` installs Vosk and enables a separate systemd user service at login. Stop with `systemctl --user disable --now grove-voice`. Restart after edits with `systemctl --user restart grove-voice`. The service can run without the dashboard. Avoid competing for the same ALSA input with the dashboard mic button.

While running, it continuously reads the default microphone at 16 kHz, segments utterances using a configurable RMS threshold and 700 ms silence, and runs Vosk locally on detected segments. Say “hey grove list tasks” or say “hey grove” followed by a separate command ending within eight seconds. This is transcript prefix detection, not a dedicated neural wake-word model. It closes capture during responses and announcements. Audio isn't saved by the service; accepted requests and answers enter the selected session history. Spoken reminders are checked roughly every ten seconds when idle and announced once per process per due item (restarts can repeat them). Without `speaker`, output goes to stdout/the service journal.

Configure `voice_service` in settings.json: `wake`, `model`, `profile`, `session`, `threshold`, eSpeak `voice`, `speed`, `volume`. Optional `button_pin` and `status_pin` are BCM GPIO numbers; install gpiozero and use distinct pins from the command LED. A button connected to ground opens the same eight-second window, and the LED marks the window and response. Leave pins null for audio-only operation. Tune threshold in the deployment environment.

## Project console, device health and recovery

Use the Memory session field as a project name. **Project & memory** opens the current project's tasks, memory editor, search and backup. Changing the session switches workspaces. New dated tasks appear as reminders (device local time); check or uncheck to complete or reopen. Clear memory erases this project's records including preferences. `/summary` shows counts and recent requests, not a generated interpretation. `/history battery` returns the three highest-ranked matching conversations; dashboard search shows up to 20. Ranking uses case-insensitive matching terms, giving more weight to questions and breaking ties by recency. Before generation the assistant retrieves up to two relevant older conversations in addition to the six most recent. Preferences enter the model prompt; small contexts may truncate them. Preferences are not neural training or guaranteed behavior.

**Diagnostics** shows a rolling set of up to 120 browser samples of CPU load, RAM and available temperature, plus the last 60 dashboard request timings (includes routing, excludes voice capture/playback). Server and resident worker memory are process RSS, not isolated model weight size. Local checks detect binaries, device nodes, Python packages and service status; these are not functional tests. The shared preview uses simulated deployment conditions, not the Pi. Use your own installation for private data; project names are not access controls.

```sh
.venv/bin/python diagnostics.py check
# Stop other mic users before sampling the quiet room and normal speech:
.venv/bin/python diagnostics.py calibrate
.venv/bin/python diagnostics.py backup settings-backup.json
.venv/bin/python diagnostics.py restore settings-backup.json
```

Calibration prints a suggested threshold; set `voice_service.threshold` manually. GPIO assignments are shown in diagnostics and edited in settings.json. Configuration restore replaces settings.json; restart affected services. Use trusted files. Configuration backups don't include model archives or studio data.

Download a plaintext JSON project backup from **Backup** and restore into a new name. It includes conversations, taught answers, notes, preferences, tasks/reminders and tool activity. Tasks receive new IDs. Restore is transactional; it does not merge into populated projects. For larger local backups beyond dashboard request limits, use:

```sh
python3 workspace.py backup workshop workshop.json
python3 workspace.py restore workshop-copy workshop.json
```

Protect the exported files. For a complete device migration also copy settings.json, models/, grove-data/ and any separate knowledge index or external model files. For a SQLite database copy, stop writers first. The browser preview is shared and temporary.

## UTF-8 and response-only dialogue training

```sh
.venv/bin/python tiny.py conversations.jsonl dialogue.npz --chat --merges 12 --context 48 --steps 500 --int8
.venv/bin/python pi_ai.py complete Hello --model dialogue.npz --temperature 0
.venv/bin/python convert.py dialogue.npz dialogue.grove
g++ -std=c++17 -O3 -fopenmp grove.cpp native.cpp -o grove
./grove dialogue.grove Hello 64 0
```

`--byte` trains BPE over all 256 UTF-8 bytes on plain text. `--chat` includes byte encoding, three reserved turn boundaries and masked next-token training. Give it one JSON object per line with `user` and `assistant` strings, or `messages` containing complete alternating `role`/`content` pairs as in conversations.jsonl. Reserve U+001D through U+001F for dialogue markers. Pass a single JSONL file directly, not the older `prepare.py` plain-text conversion. If used, `--validation` needs the same format. Only assistant response tokens and their end markers contribute to dialogue loss. Generation stops on role/end markers or the token limit. `complete` and the standalone CLI print the original prompt followed by the new text. Byte decoding replaces malformed or incomplete output sequences with U+FFFD. All normal Unicode inputs can be represented, but language competence depends on training data. New exports use GROVEB01 or GROVEC01; rebuild the executable. Existing GROVE001 models remain supported. Fine-tuning inherits the base tokenizer; don't convert legacy weights by changing the training flag.

## Context-vector retrieval and grounding

```sh
.venv/bin/python knowledge.py documents --semantic
```

The optional index stores 256-dimensional random-indexing vectors built from word co-occurrence in local passages. It combines cosine ranking with FTS5 rank, scans passage vectors per query and uses NumPy. Unlike a pretrained embedding model it cannot infer synonyms absent from the collection. Rebuild without the flag to revert to FTS only. In Model studio the context vectors checkbox applies to each whole library rebuild. Use `/ground question` to supply up to two short passages to a selected model and append the actual retrieved evidence with filenames. Local tools returns excerpts only. Generation can still be inaccurate or ignore evidence, especially with a short context.

## Model quality lab

```sh
.venv/bin/python lab.py dialogue.npz dialogue.grove --suite evaluation.jsonl > quality.json
```

Model studio → Quality lab tests the selected completed NPZ. The CLI also accepts native versions. Tests run greedy model-only completions, not calculator, memory or retrieval tools. The sample suite is a smoke test, not proof of general capability. Each JSONL case has `category`, `prompt`, exact `accept` strings and optional chronological `history` pairs. Outer whitespace is stripped. Reports include case outputs, category totals, device info (CLI), time and process RSS, not model-only RAM. The native benchmark reports request latency instead of estimating throughput from the token cap for early-stopping dialogue models. Use held-out cases and compare quality alongside latency on the target device.

## Grove v0.1 starter models and optional accelerated training

Three small native test models are in `models/`. See [release results](releases/v0.1/README.md) before using them. For the Pi, compile the existing C++ runtime or run `./install.sh`; no PyTorch is needed for inference. Example from the training set:

```sh
./grove models/Grove-Lite-v0.1.grove 'What is RAM?' 32 0
```

For training on a separate computer, use a fresh Python 3.11 environment. Install PyTorch appropriate for your CPU/GPU (tested on CPU with torch 2.6.0). The following commands use the current checkout, a 64-bit Linux machine, g++ and new output paths:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install 'numpy<2' 'torch==2.6.0'
g++ -O3 -std=c++17 -fopenmp grove.cpp native.cpp -o grove
./reproduce.sh /tmp/grove-reproduction
```

For one model or your own JSONL corpus:

```sh
python foundation.py /tmp/grove-data-v1
python accelerate_grove.py /tmp/grove-data-v1/train.jsonl /tmp/grove-data-v1/validation.jsonl \
    /tmp/my-run --preset micro --epochs 20 --batch 8 --accumulate 2 --threads 1
./grove /tmp/my-run/model.grove Hello 32 0
```

`accelerate_grove.py` is a separate CLI, not the existing NumPy dashboard trainer. It streams one JSONL file or a directory of files, fitting BPE on the first 16,384 formatted training characters only. Keep validation outside the training tree. Individual records are loaded in memory; long records use overlapping windows without scoring any response token twice. `--buffer` controls how many windows can be shuffled at once. Training memory also depends on record length, batch size, context and accumulation group. The progress log estimates time remaining after each reported epoch. Best validation weights are saved as `best.npz`, `compact.npz` and `model.grove`; `training.json` records the settings and loss curves. These are weight exports, not resumable PyTorch optimizer checkpoints. CUDA training is optional via `--device cuda`, with `--amp` for BF16-capable CUDA hardware; neither GPU path was tested here. Copy the native archive to the Pi's `models/` directory and restart the assistant. Do not install the GPU stack on the Pi just to run a `.grove` file.

## Grove v0.2 · improved curriculum and training controls

See [v0.2 results](releases/v0.2/README.md) for raw model versus assistant scores. Build the native executable as above. No PyTorch is required for the included models.

```sh
OMP_NUM_THREADS=1 ./grove models/Grove-Lite-v0.2.grove 'Explain a CPU.' 64 0
python3 lab_hybrid.py models/Grove-Lite-v0.2.grove
```

In the training environment from the v0.1 setup, `./reproduce_v02.sh /tmp/grove-v02` runs the complete new pipeline. Or run one preset:

```sh
python curriculum.py /tmp/curriculum
python accelerate_grove.py /tmp/curriculum/train.jsonl /tmp/curriculum/validation.jsonl /tmp/lite \
  --preset lite --batch 32 --epochs 18 --lr .002 --decay --dropout .1 --patience 4 --checkpoint
```

After an interruption repeat the identical command with `--resume` and keep the output directory (including `best.npz` and `state.pt`). It restores the last completed epoch, not a mid-epoch position. Dataset fingerprints and training settings must match; epochs means total epochs. `--tie` optionally shares embeddings during training and materializes the output projection on export. Epoch reports include learning rate and early-stop status. Keep checkpoints outside Git.

Hybrid routing handles simple arithmetic notation, spoken operators and `/echo`, `/upper`, `/lower`, `/reverse`. `/ground` selects short excerpts for the available prompt budget. The dashboard shows the route and, for rebuilt native workers, the geometric mean greedy token probability excluding the stop marker. This is not a calibrated estimate of factual accuracy. Native model-only evaluation remains independent of the assistant and its tools.

## Grove v0.3 · curriculum, teaching and rolling inference

See [v0.3 model card and results](releases/v0.3/README.md). Build the native engine on the device and try:

```sh
g++ -O3 -std=c++17 -fopenmp grove.cpp native.cpp -o grove
OMP_NUM_THREADS=1 ./grove models/Grove-Lite-v0.3.grove 'In brief, describe a resistor.' 64 0
```

In the optional PyTorch training environment, `./reproduce_v03.sh /tmp/experiment` runs the compact curriculum and all four presets, including Standard (256 wide, six layers, eight query and two KV heads, 512 context). `python curriculum_v3.py /tmp/full --full` writes the larger, arithmetic-heavy corpus. `--bucket` in accelerate_grove.py caches all encoded examples in RAM and groups similar lengths to reduce padding; omit it to keep streaming. The separate probes.jsonl is for testing, not training.

### Optional teacher data

```sh
python teacher_data.py /tmp/import examples.jsonl responses.jsonl
```

Use local JSONL files you supply. Supported fields: `user`/`assistant`, `instruction`/optional `input`/`output`, `prompt`/`response`, or alternating `messages`. The importer writes normalized `train.jsonl` with source hashes, record numbers and optional teacher names, plus `audit.json`. It merges exact duplicate answers for whitespace/case-normalized prompts, reports malformed rows, and retains differing answers for review. The quality hint only reflects echo, low character diversity and conflicts, not factual quality. Review the results and separate validation data before training. No external teacher service is called.

For response-token logit distillation, use an accelerated modern Grove **NPZ** teacher, at least as long-context as the student, for example:

```sh
python accelerate_grove.py /tmp/import/train.jsonl /tmp/heldout.jsonl /tmp/student --preset nano \
  --teacher /tmp/experiment/grove-lite/best.npz --mix .5 --temperature 2 --checkpoint
```

This uses the frozen teacher's tokenizer; `--merges` does not change it. Training mixes hard-label cross entropy and temperature-scaled KL on response targets only. Validation uses hard labels. Keep the same teacher and inputs for resume. `models/*.grove` are deployment artifacts, not training checkpoints.

### Native rolling cache

Set `GROVE_ROLLING=1` on native processes to use a circular KV cache with rotary models. It keeps the trained window size, feeds long prompts sequentially and keeps absolute positions as keys are evicted. Later layers may retain indirect information about older tokens, so output **can differ** from the default strict cropped-window rebuild. No cache persists across worker requests. Learned-position models continue using strict windows. Tokenization still materializes the input, and long prompt processing can cost more. For the v0.3 microbenchmark:

```sh
python benchmark_native.py models/Grove-Nano-v0.3.grove "$(python -c "print('#'*62)")" --compare-rolling --length 8
```

This synthetic input fills the 64-token window including role markers. Compare completions as well as times; early stopping can differ. Measure on your own board before selecting a mode. Do not enable rolling for reproducing the published strict-window scores.

## Grove v0.4 · accuracy, local reasoning and Pi profiling

Read the [v0.4 model card](releases/v0.4/README.md) before interpreting scores. The 1,000-question synthetic suite is intentionally narrow. Assistant tool matches are not learned neural capabilities. To try it, rebuild `grove` using `sh install.sh`, restart the dashboard and select a v0.4 model. Run the following on your target board:

```sh
python3 pi_profile.py --threads 1 2 4 > pi-results.json
OMP_NUM_THREADS=1 python3 lab_hybrid.py models/Grove-Lite-v0.4.grove
```

On aarch64 the installer targets the build CPU. Native projections use ARM signed byte dot products if enabled by that compiler target and fall back to NEON multiply/accumulate or scalar elsewhere. Rebuild when moving to a different board. `pi_profile.py` compares all v0.4 models on four fixed short prompts and includes outputs for manual inspection.

The shared assistant has additional local handlers for country capitals and codes, numeric comparisons, linear equations, simple arithmetic progressions, explicit series circuits and power calculations, reading named durations, label recall, and command references. Examples: `Solve 5x - 3 = 12`, `Which country has Lima as its capital?`, `Pump A ran for 8 minutes. Pump B ran for 3 minutes. How long did pump B run?`. These are pattern-based, not a general parser. Command references and Python examples are text, not executed. Troubleshooting replies suggest checks, not confirmed diagnoses. The route identifies the source.

### Third-party data

`countries.json` is a reduced offline extract of [GeoNames](https://www.geonames.org/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), through [geonamescache](https://github.com/yaph/geonamescache) 3.0.0 (MIT code). The extract retains country names, two-letter codes and nonempty capital names only. Geography conventions and names may vary. Rebuild with `python -m pip install geonamescache==3.0.0` and `python geography.py`. No package or network is needed at runtime. A small table was preferable here to a vector index or a general symbolic library because it supports exact bidirectional lookup without a resident external engine. The external math evaluation uses a local copy of the [GSM8K test set](https://github.com/openai/grade-school-math); source data is not redistributed.

## Read & learn · session reader and neural self-training

Use **Read & learn** below chat, or send `/study Mira built Solis in 2018. Solis is located in Bergen.` in the dashboard or terminal assistant. Ask `Who constructed Solis?`, `What year was Solis built?` or `Where is the project Mira built?`. `/ask question` also searches related sentences for partial matches. `/readings` lists passages. `/unlearn` deletes the current session's passage store and relevance weights. Clear memory removes them along with chat history. Neither operation modifies exported models or datasets. Passage text is stored locally in plaintext, including in chat history. Project history backups are not reader model backups. Use only public example text on the shared preview.

`reader.py` extracts source spans for English definitions, locations, actors, dates, durations, causes and several verb relations. Each new passage automatically generates alternate questions and refits a small pairwise logistic relevance ranker on all session examples. Duplicate text is ignored. The ranker selects among candidate facts, not among arbitrary generated sentences. A simple location join can combine two facts. Replies include source IDs and sentence quotes. Competing top-ranked facts can appear together. Saved corrections take precedence in normal chat. Only explicit study input becomes training data, never model replies. This is not unrestricted language understanding: negation, ambiguity, long passages, arbitrary pronouns, complex narratives and unsupported syntax can produce wrong or missing examples. Check the evidence. Use short passages; training and search currently scan the session collection.

For separate Transformer training, open Studio, **Load learned examples** (replaces the training editor) and train a new dialogue model. Alternatively, run an end-to-end local job with UTF-8 text files:

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python self_train.py my-run reading_example.txt --session lesson --db lesson.db
./grove my-run/reader.grove 'Who built Solis?' 64 0
OPENBLAS_NUM_THREADS=1 .venv/bin/python self_train.py next-run more.txt --db lesson.db --session lesson --base my-run/reader.npz
```

Without file arguments this uses the existing session (`assistant.db`, `default` unless changed). Each run uses a fresh output directory, replays the session's generated examples, optionally fine-tunes a chat NPZ, and writes `examples.jsonl`, `reader.npz`, `reader.grove` and `recall.json`. The recall report uses greedy NPZ answers on **training prompts**, not an independent accuracy estimate. Copy a named `.grove` export into `models/` and restart the local dashboard to select it. The session relevance model updates automatically; the larger Transformer job runs separately and never silently changes the active base weights.

## Book library · persistent long-document memory

Open **Book library** below chat, select one or more files and press **Learn books**. Use the same session after restarting. Use public samples only in the shared preview (4 MiB per file and 5 million extracted characters). The local dashboard accepts 256 MiB per file. The separate binary upload bypasses chat JSON limits; it streams to a temporary file and indexes synchronously, so large imports can occupy the dashboard. Use the CLI for larger imports or batches:

```sh
.venv/bin/python books.py --session school textbook.pdf manual.epub notes.md
.venv/bin/python books.py --session school --ask 'How is voltage measured?'
.venv/bin/python books.py --session school --export school-training.jsonl
```

The CLI defaults to `assistant.db` and session `default`; use `--db` to select another database. SQLite with FTS5 is required. Supported sources: UTF-8 TXT/Markdown, text PDFs (`.venv/bin/pip install 'pypdf>=6,<8'` or updated installer), unencrypted UTF-8 EPUB reading order, DOCX body paragraphs. PDF page numbers are physical pages; EPUB sections are spine items, not necessarily chapter numbers. No OCR, image interpretation, layout preservation or DRM support. PDF extraction and compressed archive sections may require significant memory. Check extraction quality before relying on an answer. Keep originals separately.

- `/books` lists IDs, sizes, passage and generated example counts. Identical files are deduplicated per session by SHA-256.
- `/book question` searches all books. `/book 3 question` limits retrieval to book 3. `/passage 3 10` displays the full tenth passage. `/ask question` searches studied facts and library text; ordinary questions can also match automatically. `/ground question` can supply book evidence to the selected model.
- `/removebook 3` deletes that index entry, not prior chat quotes or training exports. Clear memory removes the session library; `/unlearn` applies only to short readings. Project history exports do not back up books. Back up the database with SQLite backup or reimport the originals.

The library retains extracted text even where the pattern-based reader cannot make training pairs. It stores passages of up to 1,600 characters, searches up to 12 ranked candidates, and returns up to three cited excerpts. This is lexical retrieval, not guaranteed comprehension or whole-book synthesis. The model still sees only bounded evidence. CLI `--export` streams supported generated dialogue pairs with source and sentence evidence to a fresh JSONL file for training (e.g. `accelerate_grove.py` with separate validation and without `--bucket`). Review generated examples: they may be incorrect or incomplete. Import does not alter Transformer weights.
