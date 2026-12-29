"""Shared DOCTYPE-rejecting guards for stdlib XML parsing.

``defusedxml`` is not available in Grove's offline bundled
environments, and the stdlib ``xml.etree`` parser expands internal
entities, so an untrusted document declaring a DOCTYPE can trigger
entity-expansion (billion-laughs) denial of service. These guards
reject any DOCTYPE before the parser sees the document. They were
previously copy-pasted in ``books.py`` and ``packs08.py`` (plus an
inline check in ``web_document_worker.py``); this module is the single
implementation. Rejecting a DOCTYPE outright — rather than trying to
sanitize entity declarations — is deliberately conservative: none of
Grove's XML input formats (book packs, EPUB containers, DOCX
documents) need DTDs.
"""
import re
from xml.etree import ElementTree as _ElementTree

DEFAULT_MESSAGE = 'XML declares a DOCTYPE; entity declarations are not accepted'


class PrologGuard:
    """Stream wrapper that rejects a DOCTYPE before the XML parser sees it.

    Observed bytes are scanned until the root element opens; a DOCTYPE is
    only legal in the prolog, so comment/PI padding cannot hide one from
    the scan. Rejecting internal entities removes the billion-laughs
    expansion vector from stdlib XML parsing of book/pack files.
    """

    def __init__(self, stream):
        self._stream = stream
        self._carry = b''
        self._done = False

    def read(self, size=-1):
        chunk = self._stream.read(size)
        if chunk and not self._done:
            data = chunk.encode('utf-8', 'ignore') if isinstance(chunk, str) else chunk
            buf = self._carry + data
            if b'<!DOCTYPE' in buf:
                raise ValueError(DEFAULT_MESSAGE)
            if re.search(rb'<[A-Za-z_:\xc2-\xf4]', buf):
                self._done = True
            else:
                self._carry = buf[-8:]
        return chunk

    def close(self):
        self._stream.close()


# Compatibility alias for callers that imported the private name.
_PrologGuard = PrologGuard


def reject_doctype(data, message=DEFAULT_MESSAGE):
    """Raise ValueError if *data* (str or bytes) contains a DOCTYPE."""
    if isinstance(data, str):
        found = '<!DOCTYPE' in data
    else:
        found = b'<!DOCTYPE' in data
    if found:
        raise ValueError(message)


def require_no_doctype(data, message=DEFAULT_MESSAGE):
    """Return *data* unchanged, raising ValueError on any DOCTYPE."""
    reject_doctype(data, message)
    return data


def fromstring_no_doctype(data, message=DEFAULT_MESSAGE):
    """Parse *data* with ElementTree after rejecting any DOCTYPE."""
    require_no_doctype(data, message)
    return _ElementTree.fromstring(data)
