"""Emit a bounded UTF-8 build-log tail as an Actions error annotation."""
from pathlib import Path
import sys

text=Path(sys.argv[1]).read_text(encoding='utf8',errors='replace')
# Actions annotations may truncate large Unicode tails before the actual error.
text='\n'.join(line for line in text.splitlines() if not line.startswith('|'))
text=text.encode('utf8')[-2800:].decode('utf8',errors='replace')
print('::error::'+text.replace('%','%25').replace('\r','%0D').replace('\n','%0A'))
