"""Fail-closed resume policy; no historical event can initiate a resume."""
import re
import time
CODE = re.compile(r'^QDE_\d{3}_\d{3}$')
DEFAULT = dict(enabled=False, codes=['QDE_004_013'], delay=30, attempts=1, reset=10, recurrence=120, pause_stepper_exception=False, request_timeout=60, verify_timeout=60)

def validate(raw):
    p={**DEFAULT, **raw}
    if type(p['pause_stepper_exception']) is not bool: raise ValueError('pause_stepper_exception')
    if type(p['enabled']) is not bool or not isinstance(p['codes'],list) or any(not isinstance(c,str) or not CODE.fullmatch(c) for c in p['codes']):
        raise ValueError('Nieprawidlowa whitelista')
    for key,lo,hi in [('delay',30,120),('attempts',1,3),('reset',5,60),('recurrence',15,3600),('request_timeout',30,120),('verify_timeout',20,180)]:
        if type(p[key]) is not int or not lo<=p[key]<=hi: raise ValueError(key)
    p['codes']=sorted(set(p['codes']))
    return {k:p[k] for k in DEFAULT}

STEPPER = re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} - SET_STEPPER_ENABLE: Invalid stepper "box_stepper slot[0-3]"$')
STAMP = re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')

def pause_stepper_pattern(detail):
    """Recognize the observed pause sequence, not proof of motor health."""
    from datetime import datetime
    secondary=detail.get('secondary_errors') or []
    if len(secondary)!=1 or not STEPPER.fullmatch(secondary[0]): return False
    lines=detail.get('logs',{}).get('klippy.log','').splitlines()
    if secondary[0] not in lines: return False
    i=lines.index(secondary[0])
    before=lines[:i]; after=lines[i+1:]
    def stamp(line):
        return datetime.fromisoformat(line[:19]) if STAMP.match(line) else None
    t=stamp(secondary[0])
    def near(line,lo,hi):
        v=stamp(line)
        return v is not None and lo <= (v-t).total_seconds() <= hi
    return (any('Exiting SD card print' in l and near(l,-10,0) for l in before)
            and any('extruder has been manually disabled' in l and near(l,-10,0) for l in before)
            and any(re.search(r'Code:\s*QDE_004_013\s*;\s*Message:\s*Detected wrapping filament',l,re.I) and near(l,0,10) for l in after))

def block_reason(p,detail):
    codes={e['code'] for e in detail.get('qidi_errors',[])}
    if detail.get('confidence')!='reported' or detail.get('kind')!='automatic' or len(codes)!=1 or not codes.issubset(p['codes']): return 'Niedozwolony lub nieznany kod QIDI'
    if detail.get('errors'): return 'Niepelna diagnostyka: '+', '.join(detail['errors'])
    if detail.get('secondary_errors') and not (p.get('pause_stepper_exception') and codes=={'QDE_004_013'} and pause_stepper_pattern(detail)): return 'Dodatkowy blad: '+str(detail['secondary_errors'][0])
    # Never suppress other explicit faults even when the exact stepper pattern matches.
    raw=detail.get('logs',{}).get('klippy.log','')
    for line in raw.splitlines():
        if line in (detail.get('secondary_errors') or []): continue
        if re.search(r'thermal runaway|heater.{0,50}(?:fault|error|not heating)|\b(?:shutdown|MCU error|ADC out of range|mintemp|maxtemp|filament runout|spaghetti|motor fault|extruder jam)\b',line,re.I): return 'Dodatkowy blad: '+line
    return ''

def eligible(p, detail, row, current, now=None):
    now=time.time() if now is None else now
    if not p['enabled'] or not current.get('online') or current.get('state')!='paused' or not row.get('job') or current.get('job')!=row['job'] or current.get('pause')!=row['id']: return False
    if not p['delay']<=now-row['ts']<=180: return False
    return not block_reason(p,detail)
