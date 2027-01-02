# Hands-free wake word (optional)

Grove can listen for a wake word and then take one spoken question. It is
**off by default**, it is **opt-in for a Raspberry Pi 5 or a desktop**, and it
is **not available on the Pi Zero W profile** or in the shared preview.

Grove ships **no wake-word model**. You download one, accept its licence, and
point settings.json at the files.

## Licence first

The wake-word code is Apache-2.0 (openWakeWord, by David Scripka). The
pre-trained wake-word models are under **CC BY-NC-SA 4.0**: non-commercial use,
share-alike. The openWakeWord README also lists the embedding model as
Apache-2.0 (Google). Read the licence of each file you download before you
enable the feature. Grove does not check these terms, and it does not fetch
any model itself.

Enabling the feature requires `"accept_licence": true` in settings. Grove
refuses to listen without it.

## What you need

| File | Where it comes from | Used for |
| --- | --- | --- |
| a wake-word model, e.g. `hey_jarvis_v0.1.onnx` | openWakeWord release `v0.5.1` | the trigger |
| `melspectrogram.onnx` | openWakeWord release `v0.5.1` | audio features |
| `embedding_model.onnx` | openWakeWord release `v0.5.1` | audio features |

Use the `.onnx` files. The `.tflite` files are refused. Put them in
`models/wake/`, which Git ignores.

## Install

Install the optional libraries on a Pi 5 or a desktop. This is never part of
the Zero W install:

```
python3 -m pip install -r requirements-wakeword.txt
```

This adds openWakeWord 0.6.0 (Apache-2.0), ONNX Runtime, SciPy, scikit-learn,
tqdm and requests. NumPy stays below 2. Pip also installs `tflite-runtime`,
which openWakeWord lists as a Linux-only dependency. Grove never imports it,
so it uses disk space and nothing else.

## Settings

Add a `wake_word` block to `settings.json`. Relative paths resolve from the
Grove folder:

```json
"wake_word": {
  "enabled": true,
  "accept_licence": true,
  "model": "models/wake/hey_jarvis_v0.1.onnx",
  "melspectrogram": "models/wake/melspectrogram.onnx",
  "embedding": "models/wake/embedding_model.onnx",
  "threshold": 0.5,
  "cooldown_seconds": 2.0,
  "route_model": "Local tools",
  "profile": "Default"
}
```

- `threshold` is the score from 0 to 1 that counts as a trigger. It is not
  tuned for any real room: the project has no real-audio evaluation. Test it
  with your own voice and microphone.
- `cooldown_seconds` (0 to 60) stops one utterance from triggering twice.
- `route_model` must name one model. `Auto` is refused, because Auto routing
  needs a per-request routing id that a wake-word answer does not have.
- Unknown keys are refused. A wrong value stops the feature with the reason
  shown in the dashboard. It does not stop Grove from starting.
- Changing these settings needs a dashboard restart.

## Using it

**Dashboard.** When the feature is enabled and valid, the dashboard starts
listening at startup. A line above the message box shows the state:

- a red dot and "Listening for the wake word" while the microphone is open;
- "Wake word heard. Listening for your question…" during the command;
- "Wake word is off." when you have switched it off;
- the last heard text, so you can see what was recognised.

The **Turn off** button releases the microphone at once. **Turn on** starts
it again. If a microphone or model fault stops it, the line shows the reason
and **Turn on** retries. A settings error does not retry; fix the settings and
restart.

The **Use microphone** button pauses the wake listener while it records, then
restores it, so the two never share the device.

**Terminal.** With the feature enabled, `python3 assistant.py --wake x` waits
for the wake word instead of the fixed five-second recording. The `--wake`
phrase is ignored in that case. Press Ctrl-C to stop.

## What happens after the wake word

1. The listener scores each 80 ms frame. When the score crosses the threshold,
   it **closes the microphone** before anything else.
2. It records one **five-second** command with the same `arecord` path as the
   microphone button and transcribes it with Vosk.
3. It asks the model in `route_model` and `profile`. The question and answer are
   saved in the chat session named `wake-word`. They do not appear in your
   other sessions.
4. If a speaker is configured, it reads the answer aloud.
5. It listens again after the cooldown.

## Privacy

- Wake-word audio is scored frame by frame and dropped as soon as it is
  scored. The five-second command recording is held in memory only long enough
  to transcribe it. Nothing is written to disk. The module contains no file
  writes, and a test checks that.
- The recognised text and answer are stored as normal chat history, in the
  `wake-word` session. Clear that session to remove them.
- The dashboard status endpoint returns the last heard text (to signed-in
  users only). It returns the model's file name, never its full path.

## Limits

- The trigger is only as good as the model you choose. A false trigger or a
  missed wake word is normal. Test before you rely on it.
- The Pi 5 has not been measured here. On the development machine, the
  synthetic fixture path took about 0.4 ms per frame. That is a latency check,
  not a Pi benchmark.
- Only 16 kHz mono input is supported, through ALSA `arecord`.
- The command window is fixed at five seconds.

## Tests

```
python3 -m unittest tests.test_wake_word          # dev requirements; no wake-word libraries or models
python3 -m unittest tests.test_wake_word_runtime  # needs requirements-wakeword.txt
```

The runtime test uses synthetic ONNX fixtures in `tests/fixtures/wake_word/`.
They are not wake-word models and detect nothing real. The test checks the
call path and threshold handling only. It is skipped in CI, which does not
install the optional libraries. Run it by hand after changing `wake_word.py`
or the openWakeWord version.
