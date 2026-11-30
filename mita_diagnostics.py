"""Local per-turn measurements. No model calls, transcript storage or GPU work."""
import time
import uuid
from contextlib import contextmanager
from mita_errors import describe_error


class TurnTrace:
    def __init__(self,session,kind,reference,started=None,clock=None):
        self.clock=clock or time.monotonic
        self.started=self.clock() if started is None else started
        self.id=uuid.uuid4().hex;self.session=session;self.kind=kind;self.reference=reference
        self.marks={};self.phases={};self.details={};self.errors=[];self.attempts={};self.finished=None

    def mark(self,name,at=None):
        self.marks[name]=max(0.,(self.clock() if at is None else at)-self.started)

    @contextmanager
    def phase(self,name):
        started=self.clock()
        try:yield
        finally:self.phases[name]=self.phases.get(name,0.)+max(0.,self.clock()-started)

    def error(self,stage,error):
        data=describe_error(error,stage);self.errors.append(data);return data

    def attempt(self,stage):self.attempts[stage]=self.attempts.get(stage,0)+1

    def finish(self,status):
        if self.finished is not None:return self.finished
        self.mark('finished')
        self.finished=dict(schema_version=1,turn_id=self.id,session_id=self.session,kind=self.kind,
            status=status,reference=self.reference,seconds_to_playback_request=self.marks.get('playback_requested'),
            total_seconds=self.marks['finished'],phase_seconds={k:round(v,6) for k,v in self.phases.items()},
            marks_seconds={k:round(v,6) for k,v in self.marks.items()},details=self.details,errors=self.errors,attempts=self.attempts,
            audible_onset_measured=False)
        return self.finished


def format_turn_summary(data):
    action=data.get('details',{}).get('action')
    if action:return 'Действие: '+('не выполнено' if action['status']=='failed' else 'результат неизвестен' if action['status']=='unknown' else f"{action['seconds']:.2f} с")
    kind={'voice':'Голос','text':'Текст','warmup':'Прогрев','reminder':'Напоминание','initiative':'Инициатива'}.get(data.get('kind'),data.get('kind','Цикл'))
    value=data.get('seconds_to_playback_request')
    if data.get('status') in ('ignored','deferred'):return kind+': '+data['status']
    if value is None:return kind+': звук не запускался ('+data.get('status','неизвестно')+')'
    return kind+f': до запуска звука {value:.1f} с'

