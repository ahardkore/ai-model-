# Low-Power and Hardware

Grove assumes boards are small and refuses work they cannot do, rather
than failing mysteriously. This page collects the hardware-specific
behaviour.

## Profiles

A profile encodes machine class: assumed RAM, allowed model kinds,
request concurrency, idle behaviour. Profiles are detected
automatically; `GROVE_PROFILE` (App settings) can force one — startup
even suggests `GROVE_PROFILE=laptop` on machines that fit the modest-PC
profile, since it often feels faster there.

### Pi Zero W (original, 512 MB, single-core ARMv6)

The Zero W runs its own inference-only edition (stdlib-only install,
native decoder built for ARMv6, small bundled `.grove` models). Its
profile switches **off**: training, NumPy models, GGUF/Ollama chat,
browser research, OCR and background jobs — and answers with a reason
when something asks for them. What remains works well: dashboard,
native-model chat, document/pack lookup, tools, and worker duty for
tiny models. Details: [docs/PI_ZERO_W.md](../docs/PI_ZERO_W.md),
[docs/ZERO_W_PAIR.md](../docs/ZERO_W_PAIR.md).

### Modest PCs and laptops

The laptop-class profile caps concurrent HTTP handlers, releases idle
models sooner (300 s by default, adjustable via
`GROVE_MODEL_IDLE_SECONDS`), and prioritizes responsiveness over
background throughput (`GROVE_BACKGROUND_NICE`,
`GROVE_INFERENCE_THREADS`). Startup tuning also caps Ollama context
sizes to fit the host. Full notes: [docs/LOW_POWER.md](../docs/LOW_POWER.md).

### Pi 5 + AI HAT (Hailo)

Boards with a Hailo accelerator may use larger contexts for Ollama
models; what runs on the board alone versus on the hat is documented in
[docs/PI5_AI_HAT.md](../docs/PI5_AI_HAT.md).

## SD cards and storage wear

Constant database writes wear small flash cards. Pointing the
**data folder** at a hard drive or SSD (see
[Storage and Data](Storage-and-Data.md)) moves the write-heavy state off
the card entirely — on modest boards this is often the single most
valuable setting.

## Voice, camera, LEDs (opt-in)

On Pi-class hardware Grove can add offline speech (Vosk model
directory + speaker settings), still-camera snapshots with a labels
file, and small hardware widgets. All are settings, all off unless
configured, and none are required for chat, packs or clustering. The
voice service runs as its own service (`grove-voice`) so it works with
or without the dashboard.

## Measuring, not guessing

Performance claims vary by board, thermals and model. Measure on the
target device:

```sh
python benchmark_native.py models/<name>.grove "Hello" --threads 1 2 4
python grove_doctor.py
```

The doctor report includes host sensing, effective settings, and
recommendations for the current machine.
