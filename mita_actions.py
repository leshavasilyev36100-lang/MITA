"""Explicit, allowlisted desktop commands. No shell, model calls or autonomous actions."""
import json,os,re,sqlite3,time,uuid
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import urlsplit
BASE=Path(__file__).resolve().parent
class ActionUncertainError(RuntimeError):pass

def normalized(value):return re.sub(r'\s+',' ',str(value).lower().replace('ё','е')).strip(' .,!?:;«»"')

def website(value):
    value=str(value).strip()
    if value.startswith('www.'):value='https://'+value
    parts=urlsplit(value)
    if parts.scheme not in ('https','http') or not parts.hostname or parts.username or parts.password or any(ord(c)<33 for c in value) or any(c in value for c in '\\"<>'):
        raise ValueError('Нужна ссылка http:// или https:// без пробелов и логина в адресе.')
    if not parts.netloc or len(value)>2000:raise ValueError('Неверный адрес сайта.')
    return value

def number(text):
    text=text.strip()
    if re.fullmatch(r'\d{1,3}',text):return int(text)
    small=dict(zip('ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split(),range(20)))
    tens=dict(zip('двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто сто'.split(),range(20,101,10)))
    if text in small:return small[text]
    if text in tens:return tens[text]
    words=text.split()
    if len(words)==2 and words[0] in tens and tens[words[0]]<100 and words[1] in small and 0<small[words[1]]<10:return tens[words[0]]+small[words[1]]
    raise ValueError('Не поняла уровень громкости. Например: «Громкость сорок процентов».')

def parse_action(text):
    raw=re.sub(r'^\s*(?:мита|митта|мито|mita)[,!:]?\s*','',str(text),flags=re.I).strip()
    raw=re.sub(r'^(?:пожалуйста[, ]+|а\s+)?(?:ты\s+)?можешь\s+(?:ли\s+)?(?:ты\s+)?','',raw,flags=re.I)
    raw=re.sub(r'^пожалуйста[, ]+','',raw,flags=re.I)
    clean=normalized(raw)
    if any(c in raw for c in '\r\n\x00'):return None
    media={'пауза':'pause','поставь на паузу':'pause','поставь музыку на паузу':'pause','поставь видео на паузу':'pause','продолжи воспроизведение':'play','продолжи музыку':'play','продолжи видео':'play','возобнови воспроизведение':'play','следующий трек':'next','переключи трек':'next','предыдущий трек':'previous'}
    if clean in media:return dict(op='media',value=media[clean])
    if clean in ('выключи звук','отключи звук','убери звук'):return dict(op='mute',value=True)
    if clean in ('включи звук','верни звук'):return dict(op='mute',value=False)
    if clean in ('какая громкость','сколько сейчас громкость','покажи громкость'):return dict(op='volume_get')
    if clean in ('сделай потише','сделай тише','потише','убавь громкость','уменьши громкость'):return dict(op='volume_delta',value=-10)
    if clean in ('сделай погромче','сделай громче','погромче','прибавь громкость','увеличь громкость'):return dict(op='volume_delta',value=10)
    match=re.fullmatch(r'(?:установи |поставь |сделай )?громкость(?: на)? (.+?)(?:\s*(?:%|процент\w*))?',clean)
    if match:
        value=number(match[1])
        if not 0<=value<=100:raise ValueError('Громкость можно установить от нуля до ста процентов.')
        return dict(op='volume_set',value=value)
    match=re.fullmatch(r'(убавь|уменьши|прибавь|увеличь) громкость на (.+?)(?:\s*(?:%|процент\w*))?',clean)
    if match:
        value=number(match[2])
        if not 1<=value<=100:raise ValueError('Изменение громкости: от одного до ста процентных пунктов.')
        return dict(op='volume_delta',value=value if match[1] in ('прибавь','увеличь') else -value)
    match=re.fullmatch(r'(?:открой|открыть|запусти|запустить)\s+(.+)',raw,re.I)
    if match:
        target=re.sub(r'^пожалуйста\s+','',match[1],flags=re.I).strip()
        target=re.sub(r'\s+пожалуйста$','',target,flags=re.I)
        kind=None
        prefix=re.match(r'^(папку|программу|сайт)\s+(.+)',target,re.I)
        if prefix:kind={'папку':'folder','программу':'app','сайт':'site'}[prefix[1].lower()];target=prefix[2]
        if kind=='folder' and normalized(target) in ('проекта','с проектом'):target='проект'
        if re.match(r'^(?:https?://|www\.)',target,re.I):return dict(op='open_url',target=website(target))
        return dict(op='open_alias',alias=normalized(target),kind=kind)
    return None

class ActionStore:
    def __init__(self,path=None):
        self.path=Path(path) if path else BASE/'memory/actions.sqlite3';self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.executescript('''PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS targets(alias TEXT PRIMARY KEY,kind TEXT NOT NULL,target TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            INSERT OR IGNORE INTO settings VALUES ('enabled','true');
            INSERT OR IGNORE INTO settings VALUES ('speak','false');
            CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY,at REAL,session TEXT,request TEXT,command TEXT,status TEXT,message TEXT,seconds REAL);''')
            defaults=[('проект','folder',str(BASE)),('папка проекта','folder',str(BASE)),('ютуб','site','https://www.youtube.com/'),('яндекс','site','https://ya.ru/'),('гугл','site','https://www.google.com/'),('гитхаб','site','https://github.com/')]
            system=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32'
            defaults += [('блокнот','app',str(system/'notepad.exe')),('калькулятор','app',str(system/'calc.exe')),('проводник','app',str(system.parent/'explorer.exe'))]
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
                    for alias,value in [('загрузки','{374DE290-123F-4565-9164-39C4925E467B}'),('документы','Personal'),('рабочий стол','Desktop')]:
                        try:
                            path=os.path.expandvars(winreg.QueryValueEx(key,value)[0])
                            if Path(path).is_dir():defaults.append((alias,'folder',path))
                        except OSError:pass
            except (ImportError,OSError):pass
            # Bootstrap once: removing a default is durable, not undone on restart.
            if not c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
                c.executemany('INSERT OR IGNORE INTO targets VALUES (?,?,?)',defaults)
                c.execute("INSERT INTO settings VALUES ('seeded','true')")
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=2);c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()
    def settings(self):
        with self.connect() as c:return {r['key']:json.loads(r['value']) for r in c.execute("SELECT * FROM settings WHERE key IN ('enabled','speak')")}
    def configure(self,key,value):
        if key not in ('enabled','speak'):raise ValueError('Неизвестная настройка')
        with self.connect() as c:c.execute('UPDATE settings SET value=? WHERE key=?',(json.dumps(bool(value)),key))
    def targets(self):
        with self.connect() as c:return [dict(r) for r in c.execute('SELECT * FROM targets ORDER BY alias')]
    def add(self,alias,kind,target):
        alias=normalized(alias)
        if not alias or len(alias)>80 or not re.fullmatch(r'[\wа-яА-Я .-]+',alias):raise ValueError('Название: до 80 букв, цифр, пробелов, точек или дефисов.')
        if kind=='site':target=website(target)
        elif kind in ('app','folder'):
            p=Path(target).resolve(strict=True)
            if kind=='folder' and not p.is_dir():raise ValueError('Нужна папка.')
            if kind=='app' and (not p.is_file() or p.suffix.lower()!='.exe'):raise ValueError('Выбери исполняемый файл .exe без аргументов.')
            target=str(p)
        else:raise ValueError('Неизвестный тип объекта')
        with self.connect() as c:c.execute('INSERT INTO targets VALUES (?,?,?)',(alias,kind,target))
    def remove(self,alias):
        with self.connect() as c:c.execute('DELETE FROM targets WHERE alias=?',(alias,))
    def log(self,session,request,command,status,message,seconds):
        id=uuid.uuid4().hex
        with self.connect() as c:c.execute('INSERT INTO actions VALUES (?,?,?,?,?,?,?,?)',(id,time.time(),session,str(request)[:2000],json.dumps(command,ensure_ascii=False),status,message,seconds))
        return id
    def recent(self):
        with self.connect() as c:return [dict(r) for r in c.execute('SELECT * FROM actions ORDER BY at DESC LIMIT 100')]
    def complete(self,id,command,status,message,seconds):
        with self.connect() as c:c.execute('UPDATE actions SET command=?,status=?,message=?,seconds=? WHERE id=?',(json.dumps(command,ensure_ascii=False),status,message,seconds,id))

class ActionService:
    def __init__(self,store,backend=None):
        self.store=store
        if backend is None:
            from windows_actions import WindowsActions
            backend=WindowsActions()
        self.backend=backend
    def handle(self,text,session='',cancelled=lambda:False):
        start=time.perf_counter();command={};id=None;config=dict(speak=False)
        try:
            command=parse_action(text)
            if command is None:return None
            config=self.store.settings()
            id=self.store.log(session,text,command,'started','Запрос получен; результат ещё не известен.',0.)
            if not config['enabled']:raise ValueError('Действия выключены во вкладке «Действия».')
            if cancelled():raise ValueError('Действие отменено до выполнения.')
            if command['op']=='open_alias':
                row=next((r for r in self.store.targets() if r['alias']==command['alias'] and (command['kind'] is None or command['kind']==r['kind'])),None)
                if row is None:raise ValueError('Не нашла это название. Добавь его во вкладке «Действия» или назови один объект точнее.')
                command=dict(op='open',**row)
            if cancelled():raise ValueError('Действие отменено до выполнения.')
            if not self.store.settings()['enabled']:raise ValueError('Действия выключены до выполнения.')
            result=self.backend.execute(command)
            status=result['status'];message=result['message']
        except Exception as exc:
            status='unknown' if isinstance(exc,ActionUncertainError) else 'failed';message=str(exc) or type(exc).__name__
        seconds=time.perf_counter()-start
        if id is None:id=self.store.log(session,text,command,status,message,seconds)
        else:
            try:self.store.complete(id,command,status,message,seconds)
            except Exception:message+=' Не удалось обновить журнал; действие автоматически повторяться не будет.'
        return dict(id=id,status=status,message=message,seconds=seconds,command=command,speak=config['speak'])
