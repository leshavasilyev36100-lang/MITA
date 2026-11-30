"""Small, dependency-free launcher settings and append-only chat history."""
import json,os,uuid
from datetime import datetime
from pathlib import Path
BASE=Path(__file__).resolve().parent
ENGINES={
    'silero':('Silero v5.6 + RVC','Полностью локально. Русский голос Xenia, синтез и RVC на видеокарте.'),
    'qwen':('Qwen3 + RVC','Локально. Осторожное ускорение, прогрев при первом запуске.'),
    'f5':('F5 Russian + RVC','Локально. Привычный вариант с защитой окончаний.'),
    'edge':('Edge TTS + RVC','Синтез через интернет, преобразование голоса локально.'),
}
_components=BASE/'portable_components.json'
if _components.exists():
    _installed=json.loads(_components.read_text(encoding='utf-8'))
    ENGINES={k:v for k,v in ENGINES.items() if k in _installed['voices']}

def stamp():return datetime.now().astimezone().isoformat(timespec='seconds')
def audio_parameters(data):
    def number(key,default,low,high):
        value=data.get(key,default)
        if isinstance(value,bool):raise ValueError('Неверное числовое значение: '+key)
        try:value=int(str(value))
        except (ValueError,TypeError):raise ValueError('Введите целое число: '+key)
        if not low<=value<=high:raise ValueError(f'{key}: допустимо от {low} до {high}')
        return value
    return dict(mic_threshold=number('mic_threshold',2000,1,32767),short_dialogue=bool(data.get('short_dialogue',True)),dialogue_seconds=number('dialogue_seconds',30,5,120))
def settings():
    path=BASE/'launcher_config.json'
    if not path.exists():return dict(tts='edge',microphone=True,require_wake_word=True,**audio_parameters({}))
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if data.get('tts') not in ENGINES:raise ValueError('В launcher_config.json неизвестная TTS')
    return dict(tts=data['tts'],microphone=bool(data.get('microphone',True)),require_wake_word=bool(data.get('require_wake_word',True)),**audio_parameters(data))
def save_settings(data):
    data=dict(data,**audio_parameters(data))
    target=BASE/'launcher_config.json';temp=target.with_suffix('.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(temp,target)
class History:
    def __init__(self,folder=None):
        self.folder=Path(folder) if folder else BASE/'history'
        self.folder.mkdir(parents=True,exist_ok=True)
    def path(self,sid):
        if len(sid)!=32 or any(c not in '0123456789abcdef' for c in sid):raise ValueError('Invalid session id')
        return self.folder/(sid+'.jsonl')
    def create(self,backend,microphone,require_wake_word=False,audio=None):
        sid=uuid.uuid4().hex
        self.append(sid,dict(type='session',time=stamp(),backend=backend,microphone=microphone,require_wake_word=require_wake_word,**(audio or {})))
        return sid
    def append(self,sid,event):
        with self.path(sid).open('a',encoding='utf-8') as file:
            file.write(json.dumps(event,ensure_ascii=False)+'\n')
    def read(self,sid):
        events=[];bad=0
        for line in self.path(sid).read_text(encoding='utf-8').splitlines():
            try:
                row=json.loads(line)
                if isinstance(row,dict):events.append(row)
                else:bad+=1
            except ValueError:bad+=1
        return events,bad
    def sessions(self):
        rows=[]
        for path in self.folder.glob('*.jsonl'):
            try:
                events,bad=self.read(path.stem)
                meta=next((e for e in events if e.get('type')=='session'),{})
                messages=[e for e in events if e.get('type')=='message']
                rows.append(dict(id=path.stem,time=meta.get('time',''),backend=meta.get('backend','?'),count=len(messages),preview=next((m.get('text','') for m in messages if m.get('name')=='Ты'),'Без сообщений'),bad=bad))
            except (OSError,ValueError):continue
        return sorted(rows,key=lambda r:r['time'],reverse=True)
