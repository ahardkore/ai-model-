"""Gated host/kernel/boot configuration artifacts (foundation audit
#56/#59/#62/#63, tranche 11).

Owner-directed change: kernel/host/boot modification is available on
hosted networks under the safety acknowledgment. Grove's role stays
artifact generation — this module renders reviewed, checksummed
configuration bundles (sysctl drop-ins, systemd units, kernel-module
skeletons with Make/DKMS files, GRUB fragments, libvirt VM domains).
It never writes to /etc, /boot, or a hypervisor itself: installation
happens only through the owner's existing installer/cluster paths with
their own confirmations, and every modifiable artifact carries rollback
instructions in its header. Installer-class kinds additionally require
per-invocation installer confirmation, mirroring the REA installer
fence. The acknowledgment and installer gates are enforced here, not
just in the dashboard handler.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET

KINDS = ('sysctl', 'systemd', 'kernel_module', 'bootloader', 'vm')
INSTALLER_KINDS = frozenset({'sysctl', 'systemd', 'bootloader', 'vm'})
MAX_ITEMS = 200
_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
_MODULE_NAME = re.compile(r'^[a-z][a-z0-9_]*$')
_SYSCTL_KEY = re.compile(r'^[A-Za-z0-9_.]+$')
_VM_NAME = re.compile(r'^[a-z][a-z0-9_-]*$')

_ROLLBACK = {
    'sysctl': '# Rollback: remove this file and run `sysctl --system`, or restore prior values with sysctl -w.',
    'systemd': '# Rollback: `systemctl disable --now <unit>` and remove this file, then `systemctl daemon-reload`.',
    'bootloader': '# Rollback: restore the previous /boot/grub/grub.cfg from backup and run update-grub.',
    'vm': '<!-- Rollback: `virsh destroy <name>` then `virsh undefine <name>`; delete the disk image file. -->',
}


def _line(value, label, limit=500):
    if not isinstance(value, str) or not value or len(value) > limit \
            or '\n' in value or '\r' in value:
        raise ValueError('%s must be short single-line text.' % label)
    return value


def _abs_path(value, label):
    text = _line(value, label)
    if not text.startswith('/') or any(ord(char) < 0x21 or ord(char) == 0x7f for char in text):
        raise ValueError('%s must be an absolute path without spaces or controls.' % label)
    return text


def _escape_xml(text):
    return (text.replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def _sysctl(spec):
    settings = spec.get('settings')
    if not isinstance(settings, dict) or not 1 <= len(settings) <= MAX_ITEMS:
        raise ValueError('sysctl spec needs a settings object.')
    lines = ['# Grove hostmod sysctl drop-in (#56). Apply via owner installer paths.',
             _ROLLBACK['sysctl']]
    if not all(isinstance(key, str) for key in settings):
        raise ValueError('sysctl keys must be text.')
    for key in sorted(settings):
        if not isinstance(key, str) or not _SYSCTL_KEY.fullmatch(key):
            raise ValueError('Invalid sysctl key: %r' % (key,))
        value = settings[key]
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError('sysctl values must be scalars.')
        text = _line(str(value), 'sysctl value for %s' % key, limit=200)
        lines.append('%s = %s' % (key, text))
    filename = spec.get('file_name', '99-grove.conf')
    if not isinstance(filename, str) or not _NAME.fullmatch(filename):
        raise ValueError('Invalid file_name.')
    return {filename: '\n'.join(lines) + '\n'}


def _systemd(spec):
    unit = _line(spec.get('unit_name', ''), 'unit_name', limit=100)
    if not _NAME.fullmatch(unit):
        raise ValueError('Invalid systemd unit name.')
    if not unit.endswith('.service'):
        unit += '.service'
    unit_type = spec.get('type', 'simple')
    if unit_type not in ('simple', 'oneshot', 'forking', 'notify'):
        raise ValueError("Unit type must be 'simple', 'oneshot', 'forking', or 'notify'.")
    lines = ['# Grove hostmod systemd unit (#56).', _ROLLBACK['systemd'],
             '[Unit]',
             'Description=%s' % _line(spec.get('description', unit), 'description', limit=200),
             'After=%s' % _line(spec.get('after', 'network.target'), 'after', limit=200),
             '',
             '[Service]',
             'Type=%s' % unit_type,
             'ExecStart=%s' % _line(spec.get('exec_start', ''), 'exec_start')]
    user = spec.get('user')
    if user:
        lines.append('User=%s' % _line(user, 'user', limit=64))
    lines += ['', '[Install]', 'WantedBy=%s' % _line(spec.get('wanted_by', 'multi-user.target'), 'wanted_by', limit=100), '']
    return {unit: '\n'.join(lines)}


def _c_string(text):
    return text.replace('\\', '\\\\').replace('"', '\\"')


def _kernel_module(spec):
    name = spec.get('name', '')
    if not isinstance(name, str) or len(name) > 64 or not _MODULE_NAME.fullmatch(name):
        raise ValueError('Kernel module name must be lowercase letters/digits/underscore.')
    description = _line(spec.get('description', 'Grove-managed kernel module skeleton.'), 'description', limit=200)
    license_name = _line(spec.get('license', 'GPL'), 'license', limit=32)
    author = spec.get('author')
    source_lines = [
        '// Grove kernel module skeleton (#56/#62). Build with the Makefile;',
        '// loading is an owner installer action (insmod/modprobe) after review.',
        '#include <linux/init.h>',
        '#include <linux/module.h>',
        '#include <linux/kernel.h>',
        '',
        'static int __init %s_init(void)' % name,
        '{',
        '    pr_info("%s: loaded\\n");' % name,
        '    return 0;',
        '}',
        '',
        'static void __exit %s_exit(void)' % name,
        '{',
        '    pr_info("%s: unloaded\\n");' % name,
        '}',
        '',
        'module_init(%s_init);' % name,
        'module_exit(%s_exit);' % name,
        '',
        'MODULE_LICENSE("%s");' % _c_string(license_name),
        'MODULE_DESCRIPTION("%s");' % _c_string(description),
    ]
    if author:
        source_lines.append('MODULE_AUTHOR("%s");' % _c_string(_line(author, 'author', limit=100)))
    source_lines.append('')
    makefile = ('obj-m += %s.o\n\n'
                'KDIR ?= /lib/modules/$(shell uname -r)/build\n'
                'PWD := $(shell pwd)\n\n'
                'all:\n\t$(MAKE) -C $(KDIR) M=$(PWD) modules\n\n'
                'clean:\n\t$(MAKE) -C $(KDIR) M=$(PWD) clean\n' % name)
    dkms = ('PACKAGE_NAME="%s"\nPACKAGE_VERSION="1.0"\n'
            'BUILT_MODULE_NAME[0]="%s"\nDEST_MODULE_LOCATION[0]="/updates"\n' % (name, name))
    return {'%s.c' % name: '\n'.join(source_lines),
            'Makefile': makefile, 'dkms.conf': dkms}


def _bootloader(spec):
    timeout = spec.get('timeout', 5)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 0 <= timeout <= 120:
        raise ValueError('Boot timeout must be an integer between 0 and 120.')
    entries = spec.get('entries')
    if not isinstance(entries, (list, tuple)) or not 1 <= len(entries) <= 10:
        raise ValueError('Bootloader spec needs 1 to 10 entries.')
    default_index = spec.get('default_index', 0)
    if isinstance(default_index, bool) or not isinstance(default_index, int) \
            or not 0 <= default_index < len(entries):
        raise ValueError('default_index must point at an entry.')
    lines = ['# Grove bootloader fragment (#63). Review before merging into grub.cfg.',
             _ROLLBACK['bootloader'],
             'set timeout=%d' % timeout,
             'set default=%d' % default_index, '']
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('Each bootloader entry must be an object.')
        title = _line(entry.get('title', ''), 'entry title', limit=100)
        kernel = _abs_path(entry.get('kernel', ''), 'kernel path')
        cmdline = entry.get('cmdline', '')
        if not isinstance(cmdline, str) or len(cmdline) > 500 or '\n' in cmdline or '\r' in cmdline:
            raise ValueError('Kernel command line must be a single line.')
        lines.append("menuentry '%s' {" % title.replace("'", ''))
        lines.append('    linux %s %s' % (kernel, cmdline))
        if entry.get('initrd'):
            lines.append('    initrd %s' % _abs_path(entry['initrd'], 'initrd path'))
        lines.append('}')
        lines.append('')
    return {'grove-bootloader.cfg': '\n'.join(lines)}


def _vm(spec):
    name = spec.get('name', '')
    if not isinstance(name, str) or not _VM_NAME.fullmatch(name):
        raise ValueError('VM name must be lowercase letters/digits/dash/underscore.')
    def bounded(key, low, high):
        value = spec.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError('%s must be an integer between %d and %d.' % (key, low, high))
        return value
    vcpus = bounded('vcpus', 1, 64)
    memory_mb = bounded('memory_mb', 128, 1048576)
    disk_gb = bounded('disk_gb', 1, 4096)
    image = spec.get('image_path', '')
    disk = ''
    if image:
        disk = ('<disk type="file" device="disk"><driver name="qemu" type="qcow2"/>'
                '<source file="%s"/><target dev="vda" bus="virtio"/></disk>'
                % _escape_xml(_abs_path(image, 'image_path')))
    network = _escape_xml(_line(spec.get('network', 'default'), 'network', limit=64))
    disk_note = ('<!-- Grove VM domain (#59). Review, then define via owner installer paths. '
                 'Requested disk: %d GiB qcow2' % disk_gb)
    if image:
        disk_note += ' at %s; create with: qemu-img create -f qcow2 %s %dG. -->' % (
            _escape_xml(_abs_path(image, 'image_path')), _escape_xml(_abs_path(image, 'image_path')), disk_gb)
    else:
        disk_note += (' (no image_path given; create one with qemu-img create -f qcow2 <path> %dG, '
                      'then set image_path). -->' % disk_gb)
    xml = (
        disk_note + '\n'
        '<domain type="kvm"><name>%s</name><memory unit="MiB">%d</memory>'
        '<vcpu placement="static">%d</vcpu>'
        '<os><type arch="x86_64">hvm</type></os>'
        '%s'
        '<interface type="bridge"><source bridge="%s"/>'
        '<model type="virtio"/></interface>'
        '<graphics type="none"/>'
        '</domain>' % (_escape_xml(name), memory_mb, vcpus, disk, network))
    ET.fromstring(xml.split('\n', 1)[1])  # noqa: S314 -- parses this module's own escaped output, never untrusted input
    return {'%s.xml' % name: xml + '\n'}


_BUILDERS = {'sysctl': _sysctl, 'systemd': _systemd, 'kernel_module': _kernel_module,
             'bootloader': _bootloader, 'vm': _vm}


def generate(kind, spec):
    """Render one hostmod bundle kind into {filename: text}."""
    if kind not in _BUILDERS:
        raise ValueError('Hostmod kind must be one of: %s.' % ', '.join(KINDS))
    if not isinstance(spec, dict):
        raise ValueError('Hostmod spec must be an object.')
    return _BUILDERS[kind](spec)


def _write_private(target, text):
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(text)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def write_hostmod(directory, kind, spec, *, acknowledged, installer_confirmed):
    """Write a gated hostmod bundle (mode 0600 files) plus a manifest record."""
    if acknowledged is not True:
        raise ValueError('Host/kernel/boot modification is locked until the owner records '
                         'the safety acknowledgment (same gate as REA gated operations).')
    if kind not in _BUILDERS:
        raise ValueError('Hostmod kind must be one of: %s.' % ', '.join(KINDS))
    if kind in INSTALLER_KINDS and installer_confirmed is not True:
        raise ValueError('Host/kernel/boot modification is an installer-class action and '
                         'needs explicit per-invocation installer confirmation.')
    files = generate(kind, spec)
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for filename in sorted(files):
        target = dest / filename
        _write_private(target, files[filename])
        written.append(dict(name=filename, size=target.stat().st_size,
                            sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
    manifest = dict(kind=kind, installer_class=kind in INSTALLER_KINDS, files=written)
    manifest_path = dest / 'grove-hostmod.json'
    _write_private(manifest_path, json.dumps(manifest, indent=1, sort_keys=True) + '\n')
    return dict(name=dest.name, kind=kind, files=written,
                manifest=manifest_path.name)
