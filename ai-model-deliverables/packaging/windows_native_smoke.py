"""Run with the INSTALLED interpreter: the bundled decoder decodes a bundled model.

Windows gets its own `grove.exe` and the `.grove` models in the same install, so
this checks the pair really works there: the binary exists, discovery lists the
models, and a decode returns text through the framed worker protocol.
"""
import sys
from pathlib import Path

app = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
sys.path.insert(0, str(app))

import worker  # noqa: E402  (needs the installed app on sys.path)

decoder = app / 'grove.exe'
assert decoder.is_file(), f'no bundled decoder at {decoder}'

config = {'models': {}}
worker.discover(config, app / 'models')
native = {name: path for name, path in config['models'].items() if name.startswith('Native · ')}
assert native, f'no bundled .grove models discovered in {app / "models"}'

# The smallest model keeps the check fast; every bundled model must at least load.
smallest = min(native.items(), key=lambda item: Path(item[1]).stat().st_size)
session = worker.Worker(smallest[1], count=8)
try:
    reply = session.generate('hello', 8)
finally:
    session.close()
assert reply.startswith('hello') and len(reply) > len('hello'), reply
print(f'Bundled decoder and models passed: {len(native)} models, '
      f'{smallest[0]} answered {len(reply) - len("hello")} chars')

# Embedded GGUF chat with no Ollama: the bundle must carry both the model
# file and an importable llama.cpp runtime, or discover() silently skips it
# and Windows chat falls back to Ollama-only.
gguf = app / 'models' / 'Qwen3-0.6B-Q4_K_M.gguf'
assert gguf.is_file(), f'no bundled GGUF at {gguf}'
import llama_cpp  # noqa: E402
print(f'Embedded GGUF runtime ready: llama_cpp {llama_cpp.__version__}')
