"""Local event state and durable reminders. No LLM, GPU or external service calls."""
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

BASE=Path(__file__).resolve().parent
MAX_DELAY=7*86400
NUMBERS=dict(zip('ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split(),range(20)))
NUMBERS.update({'одну':1,'одна':1,'две':2,'двадцать':20,'тридцать':30,'сорок':40,'пятьдесят':50,'шестьдесят':60,'девяносто':90,'сто':100})

def parse_reminder(text):
    """Explicit commands only; conversation about reminders must remain conversation."""
    cleaned=re.sub(r'^\s*(?:мита|митта|мито|миты|mita)[,!:]?\s*','',text,flags=re.I).strip()
    cleaned=re.sub(r'^(?:ты\s+)?можешь\s+(?:ли\s+)?(?:ты\s+)?(?:пожалуйста\s+)?напомнить\b','напомни',cleaned,flags=re.I)
    if not re.match(r'^напомни(?:\s|,|$)',cleaned,re.I):return None
    if not re.search(r'\bчерез\b',cleaned,re.I):return None
    match=re.fullmatch(r'напомни\s+(?:мне\s+)?(?:пожалуйста[,\s]+)?через\s+(.+?)\s+(секунд\w*|минут\w*|час\w*)\s*[,.:—-]?\s+(.+)',cleaned,re.I)
    if not match:raise ValueError('Скажи, например: «Напомни через десять минут сделать перерыв».')
    amount,unit,task=match.groups();amount=amount.strip().lower()
    if amount.isdigit():number=int(amount)
    elif amount in ('пол','полчаса','половину'):number=.5
    else:
        parts=amount.split()
        if not 1<=len(parts)<=2 or any(p not in NUMBERS for p in parts):raise ValueError('Не удалось понять время. Укажи целое число секунд, минут или часов.')
        if len(parts)==2 and not (NUMBERS[parts[0]] in (20,30,40,50,60,90,100) and 0<NUMBERS[parts[1]]<10):raise ValueError('Не удалось понять число. Попробуй записать его цифрами.')
        number=sum(NUMBERS[p] for p in parts)
    seconds=int(number*(3600 if unit.lower().startswith('час') else 60 if unit.lower().startswith('минут') else 1))
    task=task.strip(' ,.!?')
    if not 5<=seconds<=MAX_DELAY:raise ValueError('Можно поставить напоминание от пяти секунд до семи дней.')
    if not task or len(task)>500:raise ValueError('Текст напоминания должен содержать от одного до пятисот символов.')
    return dict(delay=seconds,text=task)


class EventStore:
    def __init__(self,path=None,clock=None):
        self.path=Path(path) if path else BASE/'memory/events.sqlite3'
        self.clock=clock or time.time;self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript('''
            CREATE TABLE IF NOT EXISTS reminders(
              id TEXT PRIMARY KEY,text TEXT NOT NULL,due REAL NOT NULL,created REAL NOT NULL,
              status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,lease REAL,
              retry_at REAL NOT NULL DEFAULT 0,delivered REAL,error TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status,due);
            CREATE TABLE IF NOT EXISTS event_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS event_log(id INTEGER PRIMARY KEY,event_id TEXT,at REAL,action TEXT,detail TEXT);
            INSERT OR IGNORE INTO event_settings VALUES ('voice','true');
            ''')

    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=1);c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()

    def voice_enabled(self):
        with self.connect() as c:return json.loads(c.execute("SELECT value FROM event_settings WHERE key='voice'").fetchone()[0])

    def set_voice(self,enabled):
        with self.connect() as c:c.execute("UPDATE event_settings SET value=? WHERE key='voice'",(json.dumps(bool(enabled)),))

    def _log(self,c,id,action,detail=''):
        c.execute('INSERT INTO event_log(event_id,at,action,detail) VALUES (?,?,?,?)',(id,self.clock(),action,detail[:500]))

    def schedule(self,text,delay):
        text=str(text).strip();delay=float(delay)
        if not text or len(text)>500 or any(ord(ch)<32 and ch not in '\n\t' for ch in text):raise ValueError('Нужен текст от 1 до 500 символов без управляющих знаков.')
        if not 5<=delay<=MAX_DELAY:raise ValueError('Время: от 5 секунд до 7 дней.')
        row=dict(id=uuid.uuid4().hex,text=text,due=self.clock()+delay,created=self.clock(),status='pending')
        with self.connect() as c:
            c.execute('INSERT INTO reminders(id,text,due,created,status) VALUES (:id,:text,:due,:created,:status)',row)
            self._log(c,row['id'],'scheduled')
        return row

    def list(self,limit=100):
        with self.connect() as c:return [dict(r) for r in c.execute('SELECT * FROM reminders ORDER BY created DESC,rowid DESC LIMIT ?',(min(int(limit),500),))]

    def pending(self,limit=5):
        with self.connect() as c:return [dict(r) for r in c.execute("SELECT * FROM reminders WHERE status IN ('pending','delivering') ORDER BY due LIMIT ?",(min(int(limit),20),))]

    def cancel(self,id):
        with self.connect() as c:
            changed=c.execute("UPDATE reminders SET status='cancelled',lease=NULL WHERE id=? AND status IN ('pending','delivering')",(id,)).rowcount
            if changed:self._log(c,id,'cancelled')
        return bool(changed)

    def due(self):
        now=self.clock()
        with self.connect() as c:
            return bool(c.execute("SELECT 1 FROM reminders WHERE (status='pending' AND due<=? AND retry_at<=?) OR (status='delivering' AND lease<=?) LIMIT 1",(now,now,now)).fetchone())

    def claim(self):
        now=self.clock()
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute("UPDATE reminders SET status='pending',lease=NULL WHERE status='delivering' AND lease<=?",(now,))
            stale=c.execute("SELECT id FROM reminders WHERE status='pending' AND due<?",(now-900,)).fetchall()
            for r in stale:
                c.execute("UPDATE reminders SET status='missed' WHERE id=?",(r['id'],));self._log(c,r['id'],'missed','Просрочено больше чем на 15 минут')
            row=c.execute("SELECT * FROM reminders WHERE status='pending' AND due<=? AND retry_at<=? ORDER BY due,created LIMIT 1",(now,now)).fetchone()
            if not row:return None
            c.execute("UPDATE reminders SET status='delivering',lease=?,attempts=attempts+1 WHERE id=?",(now+600,row['id']))
            self._log(c,row['id'],'claimed');return dict(row)

    def active(self,id):
        with self.connect() as c:
            row=c.execute("SELECT status FROM reminders WHERE id=?",(id,)).fetchone()
        return bool(row and row[0]=='delivering')

    def release(self,id):
        with self.connect() as c:
            changed=c.execute("UPDATE reminders SET status='pending',lease=NULL,attempts=max(0,attempts-1),retry_at=0 WHERE id=? AND status='delivering'",(id,)).rowcount
            if changed:self._log(c,id,'deferred','Уступило место сообщению пользователя')

    def complete(self,id,success,error=''):
        now=self.clock()
        with self.connect() as c:
            row=c.execute("SELECT attempts,status FROM reminders WHERE id=?",(id,)).fetchone()
            if not row or row['status']!='delivering':return
            status='delivered' if success else 'failed' if row['attempts']>=2 else 'pending'
            c.execute('UPDATE reminders SET status=?,delivered=?,lease=NULL,retry_at=?,error=? WHERE id=?',
                      (status,now if success else None,now+60 if not success else 0,str(error)[:500],id))
            self._log(c,id,status,str(error))


class StateRegistry:
    """One current snapshot per source, not an ever-growing log in the prompt."""
    def __init__(self):self._states={};self._lock=threading.Lock()
    def update(self,source,value):
        value=json.loads(json.dumps(value,ensure_ascii=False))
        with self._lock:
            if self._states.get(source)==value:return False
            self._states[source]=value;return True
    def remove(self,source):
        with self._lock:return self._states.pop(source,None) is not None
    def snapshot(self):
        with self._lock:return json.loads(json.dumps(self._states,ensure_ascii=False))


class EventRuntime:
    def __init__(self,store,clock=None):
        self.store=store;self.clock=clock or time.monotonic;self.states=StateRegistry()
        self.last_activity=self.clock();self.last_delivery=float('-inf');self._last_poll=float('-inf');self._due=False
    def user_activity(self):self.last_activity=self.clock()
    def ready(self,typed_pending=False,dialogue_open=False):
        now=self.clock()
        if typed_pending or dialogue_open or now-self.last_activity<8 or now-self.last_delivery<30:return False
        if now-self._last_poll>=1:
            self._due=self.store.due();self._last_poll=now
        return self._due
    def take(self):
        row=self.store.claim();self._due=False;self._last_poll=float('-inf')
        if row:self.last_delivery=self.clock()
        return row
