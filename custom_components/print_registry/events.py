"""Persistent diagnostic journal, separate from print accounting."""
import sqlite3
import time
import uuid
from contextlib import closing


def observe(path, job, filename, state, message):
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS diagnostic_events (id TEXT PRIMARY KEY, ts REAL, job TEXT, filename TEXT, kind TEXT, message TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS diagnostic_state (id INTEGER PRIMARY KEY, job TEXT, state TEXT, message TEXT, pause TEXT)')
        old = db.execute('SELECT job,state,message,pause FROM diagnostic_state WHERE id=1').fetchone()
        pause = old[3] if old and old[0]==job and old[1]=='paused' and state=='paused' else None
        rows=[]
        def add(kind, msg):
            row=(uuid.uuid4().hex,time.time(),job,filename,kind,msg)
            db.execute('INSERT INTO diagnostic_events VALUES (?,?,?,?,?,?)',row)
            rows.append(dict(zip(('id','ts','job','filename','kind','message'),row)))
            return row[0]
        if state=='paused' and not pause:
            pause=add('pause',message or 'Nieustalona przyczyna pauzy')
        elif old and old[1]=='paused' and old[0]==job and state=='printing':
            add('resume','Wydruk wznowiony')
        if state in ('error','cancelled','complete') and (not old or old[:2]!=(job,state)):
            add(state,message or 'Brak komunikatu drukarki')
        if message and state in ('printing','paused','error') and (not old or old[:3]!=(job,state,message)) and not any(r['message']==message for r in rows):
            add('message',message)
        db.execute('INSERT OR REPLACE INTO diagnostic_state VALUES (1,?,?,?,?)',(job,state,message,pause))
        db.execute('DELETE FROM diagnostic_events WHERE ts < ?', (time.time()-90*86400,))
        return rows,pause


def read(path):
    with closing(sqlite3.connect(path, timeout=15)) as db:
        db.row_factory=sqlite3.Row
        try:
            return [dict(r) for r in db.execute('SELECT * FROM diagnostic_events ORDER BY ts DESC LIMIT 500')]
        except sqlite3.OperationalError as exc:
            if 'no such table' not in str(exc): raise
            return []


def save_diagnosis(path, token, payload):
    import json
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS diagnostic_details (id TEXT PRIMARY KEY, payload TEXT)')
        db.execute('INSERT OR REPLACE INTO diagnostic_details VALUES (?,?)',(token,json.dumps(payload,ensure_ascii=False)))
        db.execute('DELETE FROM diagnostic_details WHERE id NOT IN (SELECT id FROM diagnostic_events)')


def detail(path, token):
    import json
    with closing(sqlite3.connect(path, timeout=15)) as db:
        try: row=db.execute('SELECT payload FROM diagnostic_details WHERE id=?',(token,)).fetchone()
        except sqlite3.OperationalError: return {}
        return json.loads(row[0]) if row else {}


def read_summary(path):
    import json
    rows=read(path)
    with closing(sqlite3.connect(path,timeout=15)) as db:
        try: details=dict(db.execute('SELECT id,payload FROM diagnostic_details'))
        except sqlite3.OperationalError: details={}
    for row in rows:
        if row['id'] in details:
            d=json.loads(details[row['id']]); row['diagnosis']={k:d.get(k) for k in ('kind','reason','source','confidence','updated','qidi_errors','secondary_errors','classifier_version')}
    return rows


def settings(path, value=None):
    import json
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS resume_settings (id INTEGER PRIMARY KEY, payload TEXT)')
        if value is not None: db.execute('INSERT OR REPLACE INTO resume_settings VALUES (1,?)',(json.dumps(value),))
        row=db.execute('SELECT payload FROM resume_settings WHERE id=1').fetchone()
        return json.loads(row[0]) if row else {}


def journal(path, row, kind, message):
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        entry=(uuid.uuid4().hex,time.time(),row['job'],row['filename'],kind,message)
        db.execute('INSERT INTO diagnostic_events VALUES (?,?,?,?,?,?)',entry)
        return dict(zip(('id','ts','job','filename','kind','message'),entry))


def claim(path,row,limit,reset,continuous_since,recurrence=120, pending_timeout=135):
    # Persist reservation before the POST; timeout or crash never triggers a retry of this pause.
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS resume_attempts (pause TEXT PRIMARY KEY, job TEXT, ts REAL)')
        db.execute('BEGIN IMMEDIATE')
        _resume_table(db)
        db.execute("CREATE TABLE IF NOT EXISTS resume_deadlines (job TEXT PRIMARY KEY, deadline REAL)")
        if db.execute('SELECT 1 FROM resume_guard WHERE job=? AND blocked=1',(row['job'],)).fetchone(): return False
        if db.execute('SELECT 1 FROM resume_attempts WHERE pause=?',(row['id'],)).fetchone(): return False
        cutoff=0
        if continuous_since and row['ts']-continuous_since>=reset*60: cutoff=continuous_since
        count=db.execute('SELECT COUNT(*) FROM resume_attempts WHERE job=? AND ts>=?',(row['job'],cutoff)).fetchone()[0]
        if count>=limit: return False
        db.execute('INSERT INTO resume_attempts VALUES (?,?,?)',(row['id'],row['job'],time.time()))
        db.execute('INSERT OR REPLACE INTO resume_guard VALUES (?,?,?,?,?,?)',(row['job'],row['id'],time.time(),recurrence,None,0))
        db.execute('INSERT OR REPLACE INTO resume_deadlines VALUES (?,?)',(row['job'],time.time()+pending_timeout))
        return True


def migrate(path, classifier, version, force=False):
    import json
    count=0
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        try: rows=db.execute("SELECT e.id,e.message,d.payload FROM diagnostic_events e LEFT JOIN diagnostic_details d ON e.id=d.id WHERE e.kind='pause'").fetchall()
        except sqlite3.OperationalError: return 0
        for token,message,raw in rows:
            if not raw: continue
            old=json.loads(raw)
            if not force and old.get('classifier_version')==version: continue
            if old.get('confidence')=='reported': continue
            updated=classifier(old.get('message') or message,old.get('logs',{}))
            if updated.get('confidence')=='reported' or old.get('confidence')!='candidate': old.update(updated)
            old['classifier_version']=version
            db.execute('UPDATE diagnostic_details SET payload=? WHERE id=?',(json.dumps(old,ensure_ascii=False),token)); count+=1
    return count


def _resume_table(db):
    db.execute('CREATE TABLE IF NOT EXISTS resume_guard (job TEXT PRIMARY KEY, pause TEXT, sent REAL, window INTEGER, resumed REAL, blocked INTEGER)')


def guard_observe(path, job, state, pause, now=None):
    now=time.time() if now is None else now
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        _resume_table(db)
        row=db.execute('SELECT pause,sent,window,resumed,blocked FROM resume_guard WHERE job=?',(job,)).fetchone()
        if not row or row[4]: return False
        original,sent,window,resumed,_=row
        db.execute("CREATE TABLE IF NOT EXISTS resume_deadlines (job TEXT PRIMARY KEY, deadline REAL)")
        deadline=db.execute("SELECT deadline FROM resume_deadlines WHERE job=?",(job,)).fetchone()
        expires=deadline[0] if deadline else sent+135
        if state=='printing' and resumed is None:
            db.execute('UPDATE resume_guard SET resumed=? WHERE job=?',(now,job))
        elif state in ('error','paused') and ((pause!=original and (resumed is None or now-resumed<=window)) or (resumed is None and now>=expires)):
            db.execute('UPDATE resume_guard SET blocked=1 WHERE job=?',(job,)); return True
        return False


def block(path,job):
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        _resume_table(db)
        db.execute('UPDATE resume_guard SET blocked=1 WHERE job=?',(job,))


def guard_status(path,job,unlock=False):
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        _resume_table(db)
        if unlock: db.execute('DELETE FROM resume_guard WHERE job=?',(job,))
        row=db.execute('SELECT blocked FROM resume_guard WHERE job=?',(job,)).fetchone()
        return bool(row and row[0])


def statistics(path):
    with closing(sqlite3.connect(path,timeout=15)) as db:
        try: rows=db.execute("SELECT job,kind,ts FROM diagnostic_events WHERE job IS NOT NULL AND job!='' ORDER BY ts,id").fetchall()
        except sqlite3.OperationalError: return {}
    result={}
    for job,kind,ts in rows:
        s=result.setdefault(job,dict(pauses=0,attempts=0,automatic=0,manual=0,unattributed=0,blocked=0,pause_seconds=0,open_pause=None,pending=False))
        if kind=='pause':
            s['pauses']+=1; s['open_pause']=ts; s['pending']=False
        elif kind=='auto_attempt': s['attempts']+=1; s['pending']=True
        elif kind=='auto_blocked': s['blocked']+=1
        elif kind=='resume':
            if s['open_pause'] is not None: s['pause_seconds']+=max(0,ts-s['open_pause']); s['open_pause']=None
            s['unattributed']+=1
        elif kind in ('auto_sent','manual_confirmed'):
            if s['unattributed']>0:
                s['unattributed']-=1; s['automatic' if kind=='auto_sent' else 'manual']+=1
            s['pending']=False
        elif kind in ('complete','cancelled','error') and s['open_pause'] is not None:
            s['pause_seconds']+=max(0,ts-s['open_pause']); s['open_pause']=None
    for s in result.values():
        s.pop('pending'); s['pause_seconds']=round(s['pause_seconds']); s['partial']=True
    return result


def late_confirmation(path,job,pause):
    if not job or not pause: return False
    with closing(sqlite3.connect(path,timeout=15)) as db, db:
        _resume_table(db)
        row=db.execute('SELECT pause,blocked,resumed FROM resume_guard WHERE job=?',(job,)).fetchone()
        if not row or row[0]!=pause or not row[1] or row[2] is not None: return False
        db.execute('UPDATE resume_guard SET resumed=? WHERE job=?',(time.time(),job))
        return True
