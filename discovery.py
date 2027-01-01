"""Optional mDNS announcement of Grove services (`_grove._tcp`).

When ``avahi-publish`` is available (Raspberry Pi OS ships Avahi), the
dashboard and cluster workers announce themselves on the LAN so other
Grove instances and humans can find them as ``<hostname>.local``
without hunting IP addresses. Announcements carry only the service
type, port, role, and Grove version — never tokens or paths.

Policy: advertise only when bound to a non-loopback address (or when
``GROVE_MDNS=on`` forces it), never in shared preview, and never when
``GROVE_MDNS=off``. Missing avahi-publish silently disables discovery;
announcement failures never block startup.
"""
import os
import re
import shutil
import socket
import subprocess

SERVICE_TYPE = '_grove._tcp'
_LOOPBACK = frozenset({'127.0.0.1', 'localhost', '::1', ''})


def _setting():
    return os.environ.get('GROVE_MDNS', '').strip().lower()


def should_announce(bind, preview=False):
    """Whether this bind should be mDNS-announced under current env."""
    setting = _setting()
    if setting == 'off' or preview:
        return False
    if setting == 'on':
        return True
    return str(bind).strip().lower() not in _LOOPBACK


def binary():
    return shutil.which('avahi-publish')


def service_name(role, hostname=None):
    host = str(hostname if hostname is not None else socket.gethostname())
    host = re.sub(r'[^A-Za-z0-9_-]+', '-', host).strip('-')[:32] or 'this-host'
    label = 'coordinator' if role == 'coordinator' else 'worker'
    return 'Grove %s (%s)' % (label, host)


def _version():
    try:
        from cluster_setup import grove_version
        text = grove_version()
    except Exception:
        text = 'unknown'
    return re.sub(r'[^A-Za-z0-9._-]+', '-', str(text)).strip('-')[:40] or 'unknown'


class Announcement:
    """Handle for a running avahi-publish process."""

    def __init__(self, process):
        self.process = process

    def stop(self):
        process = self.process
        if process is None:
            return
        self.process = None
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
        except (OSError, subprocess.SubprocessError):
            pass

    def alive(self):
        return self.process is not None and self.process.poll() is None


def announce(role, port):
    """Start announcing `_grove._tcp` for role on port; None if unavailable."""
    try:
        if _setting() == 'off':
            return None
        found = binary()
        if not found:
            return None
        if type(port) is not int or not 1 <= port <= 65535:
            return None
        label = 'coordinator' if role == 'coordinator' else 'worker'
        argv = [found, '-s', service_name(label), SERVICE_TYPE, str(port),
                'role=' + label, 'version=' + _version()]
        process = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Announcement(process)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
