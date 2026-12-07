"""JSON is a strict YAML subset; avoid a runtime YAML dependency."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = json.loads((ROOT / 'config.yaml').read_text())

def state_dir():
    p = Path(os.environ.get('ROOT_RID_HOME', Path.home() / '.local/share/root-rid'))
    p.mkdir(parents=True, exist_ok=True)
    return p

def load():
    p = state_dir() / 'settings.json'
    values = {**DEFAULTS, **(json.loads(p.read_text()) if p.exists() else {})}
    return validate(values)

def validate(values):
    for key in ('queue_size', 'max_tracks', 'inactive_seconds', 'retention_days', 'dedup_seconds', 'refresh_seconds'):
        if not isinstance(values[key], (float, int)) or not 0 < values[key] <= 100000:
            raise ValueError('Invalid setting: ' + key)
    for key in ('wifi_interface', 'ble_adapter'):
        if values.get(key) is not None and (not isinstance(values[key], str) or not __import__('re').fullmatch(r'[A-Za-z0-9_.:-]{1,32}', values[key])):
            raise ValueError('Invalid interface: ' + key)
    if not isinstance(values['auto_usb_monitor'],bool) or not isinstance(values['wifi_channel'],int) or not 1 <= values['wifi_channel'] <= 196:
        raise ValueError('Invalid monitor/channel setting')
    if values['log_level'] not in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
        raise ValueError('Invalid log level')
    for key in ('queue_size', 'max_tracks', 'retention_days'):
        if not isinstance(values[key], int):
            raise ValueError('Integer required: ' + key)
    return values

def save(values):
    p = state_dir() / 'settings.json'
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps({**DEFAULTS, **values}, indent=2))
    tmp.replace(p)
