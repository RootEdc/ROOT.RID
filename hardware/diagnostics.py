"""Read-only capability discovery; command failures stay visible in the report."""
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

def run(args):
    try:
        args = list(args)
        if '/' not in args[0]:
            args[0] = shutil.which(args[0]) or next((str(Path(base) / args[0]) for base in ('/usr/sbin', '/sbin') if (Path(base) / args[0]).exists()), args[0])
        p = subprocess.run(args, text=True, capture_output=True, timeout=8)
        return {'command': args, 'code': p.returncode, 'stdout': p.stdout[:48000], 'stderr': p.stderr[:4000]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'command': args, 'code': -1, 'error': str(exc)}

def monitor_interfaces():
    r = run(['iw', 'dev'])
    found, current = [], None
    for line in r.get('stdout', '').splitlines():
        if line.strip().startswith('Interface '):
            current = line.strip().split()[1]
        if current and line.strip() == 'type monitor':
            found.append(current)
    return found

def rss_mb():
    p = Path('/proc/self/status')
    if p.exists():
        m = re.search(r'VmRSS:\s+(\d+)', p.read_text())
        return round(int(m[1]) / 1024, 1) if m else None
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024), 1)

def diagnose():
    commands = {
        'distribution': ['cat', '/etc/os-release'], 'memory': ['free', '-m'],
        'usb': ['lsusb'], 'network': ['ip', '-details', '-json', 'link'],
        'wifi_interfaces': ['iw', 'dev'], 'wifi_capabilities': ['iw', 'phy'],
        'drivers': ['lsmod'], 'driver_8812au': ['modinfo', '8812au'],
        'driver_8821au': ['modinfo', '8821au'], 'bluetooth': ['btmgmt', 'info'],
        'hci': ['hciconfig', '-a'], 'bluetooth_sysfs': ['ls', '-l', '/sys/class/bluetooth'],
        'rfkill': ['rfkill', 'list'], 'framebuffer': ['fbset', '-s'],
        'display': ['sh', '-c', 'cat /sys/class/graphics/fb*/virtual_size 2>/dev/null'],
        'keyboard': ['cat', '/proc/bus/input/devices'],
        'launcher_processes': ['ps', '-eo', 'pid,comm,args'],
        'desktop_launchers': ['ls', '/usr/share/applications'],
    }
    disk = shutil.disk_usage('/')
    return {'platform': platform.platform(), 'kernel': platform.release(), 'architecture': platform.machine(),
            'python': platform.python_version(), 'terminal': list(shutil.get_terminal_size()),
            'disk_free_bytes': disk.free, 'rss_mb': rss_mb(), 'ssh_connection': bool(os.environ.get('SSH_CONNECTION')),
            'checks': {key: run(cmd) for key, cmd in commands.items()},
            'limitations': ['Controller BLE extended/LE Coded features require btmgmt/HCI output and a real reception test.',
                            'Driver presence does not establish monitor or NAN reception quality.',
                            'No kernel, interfaces or launcher files modified.']}
