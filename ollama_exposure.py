"""Where Grove sends Ollama requests, and whether that endpoint is exposed.

Grove's ``ollama:`` chat and the doctor both read the endpoint from
``hailo_hat.ollama_endpoint()``: ``GROVE_OLLAMA_HOST`` (default loopback)
and ``GROVE_OLLAMA_PORT``. Ollama's API has no authentication, and its
``/api/create`` and ``/api/blobs`` routes accept uploaded GGUF data, so a
server that other hosts can reach can be crashed or exhausted by a crafted
upload (upstream issue ollama/ollama#16189).

Two checks, both read-only:

* ``exposed``: the configured client endpoint is not loopback. A name other
  than ``localhost`` counts as exposed, because it cannot be shown to be
  loopback without a lookup.
* ``old``: the server reports a version below ``MINIMUM_VERSION``, the first
  release that contains upstream PR ollama/ollama#17062 ("harden GGUF create
  flows"). The PR is a partial fix, so this is a floor, not a clearance.

Grove checks where it connects. It cannot see the bind address of an Ollama
server that the owner started elsewhere; docs/ARCHITECTURE.md explains how
to check that by hand.
"""
import ipaddress
import json
import re
from http.client import HTTPConnection, HTTPException

import hailo_hat

MINIMUM_VERSION = (0, 31, 2)
MAX_BODY = 4096
_VERSION = re.compile(r'^v?(\d+)\.(\d+)\.(\d+)(?:[-+][0-9A-Za-z.+-]*)?$')


def parse_version(text):
    """``(major, minor, patch)`` for ``0.31.2``, ``v0.40.26`` or ``0.31.2-rc1``; else None."""
    if not isinstance(text, str):
        return None
    match = _VERSION.match(text.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def is_loopback(host):
    """True only when the host is provably this machine.

    Literal loopback addresses and the name ``localhost`` qualify. Any other
    name is treated as not loopback, because proving it would need a lookup.
    """
    if not isinstance(host, str):
        return False
    name = host.strip().strip('[]').casefold()
    if name == 'localhost':
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_loopback


def probe_version(host, port, timeout=1.0):
    """Ask the server for its version with ``GET /api/version``.

    Returns the version string, or None when the server is unreachable, does
    not answer 200 with a small JSON object, or reports something that is not
    a version. Nothing is sent but this one GET.
    """
    try:
        conn = HTTPConnection(host, int(port), timeout=timeout)
        try:
            conn.request('GET', '/api/version')
            response = conn.getresponse()
            if response.status != 200:
                return None
            raw = response.read(MAX_BODY + 1)
        finally:
            conn.close()
    except (OSError, HTTPException, ValueError, TypeError):
        return None
    if len(raw) > MAX_BODY:
        return None
    try:
        version = json.loads(raw.decode('utf-8')).get('version')
    except (ValueError, AttributeError):
        return None
    return version if parse_version(version) is not None else None


def assess(host, version):
    """Problem keys for an endpoint: any of ``exposed`` and ``old``."""
    problems = []
    if not is_loopback(host):
        problems.append('exposed')
    parsed = parse_version(version)
    if parsed is not None and parsed < MINIMUM_VERSION:
        problems.append('old')
    return problems


def report(probe=True, timeout=1.0):
    """The endpoint Grove uses, whether it is loopback, and any problems.

    ``probe=False`` makes no network request, which is what the dashboard's
    cached summary needs.
    """
    host, port = hailo_hat.ollama_endpoint()
    version = probe_version(host, port, timeout) if probe else None
    return dict(host=host, port=port, loopback=is_loopback(host), version=version,
                minimum='%d.%d.%d' % MINIMUM_VERSION, problems=assess(host, version))
