"""Emit a bounded UTF-8 build-log tail as an Actions error annotation."""
from pathlib import Path
import sys

text=Path(sys.argv[1]).read_text(encoding='utf8',errors='replace')[-12000:]
print('::error::'+text.replace('%','%25').replace('\r','%0D').replace('\n','%0A'))
