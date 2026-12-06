"""Conservative pause classification from timestamped evidence."""
import re
from datetime import datetime

AFTER_SECONDS = 30
QIDI_CODE = re.compile(r"\bCode\s*:\s*(QDE_[A-Z0-9_]+)\s*;\s*Message\s*:\s*([^\r\n]+)", re.I)

RULES = [
 ('automatic','Wykryto splatanie filamentu',r'detected wrapping filament|filament.{0,30}(?:tangle|entangl)'),
 ('automatic','Wykrycie spaghetti',r'spaghetti.{0,60}(detect|alarm|error)|(?:detect|alarm).{0,60}spaghetti'),
 ('automatic','Brak filamentu',r'filament.{0,40}(runout|run.out|empty)|runout.{0,40}filament'),
 ('automatic','Problem podawania filamentu',r'(?:filament|feed|extrud|load|unload).{0,50}(?:jam|blocked|fail|error|stuck)|(?:fail|error).{0,50}(?:filament|feed|load|unload)'),
 ('automatic','Blad temperatury',r'thermal runaway|heater.{0,50}(?:not heating|error|fault)|(?:adc out of range|mintemp|maxtemp)'),
 ('automatic','Blad QIDI Box',r'(?:box|ams).{0,40}(?:error|fault|jam|fail)'),
]
STAMP=re.compile(r'^\[?(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})')

def window(text, ts, tz):
    out=[]; active=False
    for line in text.splitlines():
        m=STAMP.match(line)
        if m:
            try: t=datetime.fromisoformat(' '.join(m.groups())).replace(tzinfo=tz).timestamp(); active=ts-60<=t<=ts+AFTER_SECONDS
            except ValueError: active=False
        if active and not re.search(r'\bStats \d',line): out.append(line[:2000])
    return '\n'.join(out)[-24000:]

def qidi_evidence(message, logs):
    found=[]
    for source, raw in [('Komunikat drukarki',message), *logs.items()]:
        for match in QIDI_CODE.finditer(raw):
            code, description=match.groups()
            item={'code':code.upper(),'message':description.strip(),'source':source}
            if item not in found: found.append(item)
    return found


def classify(message, logs):
    evidence=qidi_evidence(message,logs)
    # Explicit manufacturer reports outrank heuristic keyword matches.
    if evidence:
        live=[e for e in evidence if e['source']=='Komunikat drukarki']
        preferred=live or [e for e in evidence if e['source']=='klippy.log'] or evidence
        codes={e['code'] for e in preferred}
        if len(codes)>1:
            return 'unknown','Kilka kodow QIDI: '+', '.join(sorted(codes)),'Logi QIDI','candidate'
        e=preferred[-1]
        label='Wykryto splatanie filamentu' if e['code']=='QDE_004_013' else e['message']
        return 'automatic',label+' ('+e['code']+')',e['source'],'reported'

    # Only live diagnostic messages provide strong evidence. Log matches are candidates.
    for kind, reason, pattern in RULES:
        if re.search(pattern,message,re.I): return kind,reason,'Komunikat drukarki', 'reported'
    candidates=[]
    for source, raw in logs.items():
        for kind,reason,pattern in RULES:
            for line in raw.splitlines():
                if re.search(pattern,line,re.I): candidates.append((reason,source,line)); break
    reasons={c[0] for c in candidates}
    if len(reasons)==1:
        return 'unknown','Podejrzenie: '+candidates[0][0],candidates[0][1],'candidate'
    if len(reasons)>1: return 'unknown','Kilka mozliwych przyczyn: '+', '.join(sorted(reasons)),'Logi','candidate'
    return 'unknown','Nieustalona przyczyna pauzy','Brak jednoznacznego dowodu','unknown'

VERSION='0.2.3'

def payload_from_saved(message,logs):
    kind,reason,source,confidence=classify(message,logs)
    return dict(kind=kind,reason=reason,source=source,confidence=confidence,qidi_errors=qidi_evidence(message,logs),secondary_errors=[line for line in logs.get('klippy.log','').splitlines() if 'Invalid stepper' in line],classifier_version=VERSION)
