"""Compact, read-only presentation of unverified radio observations."""
import time


def shorten(value, width, middle=False):
    value=str(value)
    width=max(0,width)
    if len(value)<=width:return value
    if width<=3:return value[:width]
    if middle:
        left=(width-3+1)//2
        return value[:left]+'...'+value[-(width-3-left):] if width-3-left else value[:left]+'...'
    return value[:width-3]+'...'


def radio(track):
    channel=track.get('channel')
    return {'wifi-beacon':'W'+(str(channel) if channel else '?'),
            'wifi-nan':'N'+(str(channel) if channel else '?'),
            'ble-legacy':'B4','ble-extended':'B5','ble-unknown-phy':'BLE'}.get(track.get('transport'),'?')


def radio_state(value):
    value=str(value)
    if 'RX' in value:return 'RX'
    if value.lower() in ('off','stopped'):return 'OFF'
    if any(x in value.lower() for x in ('waiting','adb mode','enabling')):return 'WAIT'
    return 'ERR'


def age(track, now=None):
    now=time.monotonic() if now is None else now
    seconds=max(0,now-track.get('seen_monotonic',now))
    if seconds<1:return 'now'
    if seconds<60:return f'{int(seconds)}s'
    if seconds<3600:return f'{int(seconds//60)}m'
    return f'{int(seconds//3600)}h'


def model_label(track):
    matches=track.get('matches',[])
    models={(m.get('manufacturer','Unknown'),m['model']) for m in matches if m.get('model') and m.get('kind')!='oui'}
    if len(models)==1:
        maker,model=next(iter(models))
        return maker+' / '+model
    if len(models)>1:return f'Ambiguous: {len(models)} models'
    makers=sorted({m['manufacturer'] for m in matches if m.get('manufacturer')})
    if makers:
        prefix='Radio: ' if all(m.get('kind')=='oui' for m in matches) else 'Maker: '
        return prefix+' / '.join(makers)+'; model unknown'
    return 'Model unknown'


def card(track, width, selected=False, now=None):
    marker='>' if selected else ' '
    rssi=track.get('rssi')
    signal=f'{rssi}dBm' if rssi is not None else '--dBm'
    suffix=' '+radio(track)+' '+signal
    available=max(1,width-2-len(suffix))
    identifier=track.get('identifier') or track.get('source','Awaiting ID')
    first=marker+' '+shorten(identifier,available,middle=True).ljust(available)+suffix
    elapsed=age(track,now)
    second='  '+shorten(model_label(track),max(1,width-3-len(elapsed))).ljust(max(1,width-3-len(elapsed)))+' '+elapsed
    return first[:width],second[:width]


def clock(timestamp):
    try:return time.strftime('%H:%M:%S',time.localtime(timestamp))
    except (ValueError,OSError,TypeError):return '--:--:--'


def details(track):
    if track is None:return ['Signal no longer active','Esc/Z returns to the list']
    loc=track.get('claims',{}).get('Location',{})
    auth=track.get('claims',{}).get('Authentication',{}).get('authentication','unverified')
    number=lambda value:'--' if value is None else f'{value:g}'
    lines=['SYNTHETIC LAB CLAIMS' if track.get('synthetic') else 'UNVERIFIED BROADCAST CLAIMS',
           'ID: '+(track.get('identifier') or 'awaiting Basic ID'),
           model_label(track),
           f"{radio(track)} RSSI {track.get('rssi') if track.get('rssi') is not None else '--'} dBm  CH {track.get('channel') or '--'}",
           f"Claimed H:{number(loc.get('height'))}m V:{number(loc.get('speed'))}m/s",
           f"First {clock(track.get('first_seen'))} Last {clock(track.get('last_seen'))}",
           'ID type: '+track.get('id_type','unknown'),
           'Transport: '+track.get('transport','unknown'),
           'Source MAC: '+track.get('source','unknown'),
           'Authentication: '+auth]
    if loc.get('position_available'):
        lines += [f"Claimed lat: {loc.get('latitude')}",f"Claimed lon: {loc.get('longitude')}",'Position is not verified']
    matches=track.get('matches',[])
    if not matches:lines.append('No identification match')
    for match in matches:
        lines += ['Candidate: '+match.get('manufacturer','Unknown')+' / '+((match.get('model') or 'model unknown') if match.get('kind')!='oui' else 'radio vendor only'),
                  'Confidence: '+match.get('confidence','unknown')+' ('+match.get('kind','unknown')+')',
                  'Evidence: '+match.get('source','unknown'),
                  'Data date: '+(match.get('updated') or 'unknown')]
    return lines
