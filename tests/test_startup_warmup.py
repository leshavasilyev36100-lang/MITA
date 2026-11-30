import sys,tempfile,threading,unittest,json,types,io,queue
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import numpy as np,soundfile as sf
from assistant import MitaAssistant
from mita_memory import MemoryStore
WORK=Path(__file__).resolve().parent

class WarmupTests(unittest.TestCase):
    def setUp(self):
        self.folder=Path(tempfile.mkdtemp(prefix='startup_test_',dir=WORK));self.trace=[]
        self.a=MitaAssistant.__new__(MitaAssistant)
        a=self.a;a.memory=MemoryStore(self.folder/'memory.sqlite3');a.session_id='test';a.stop_event=threading.Event();a.microphone=True;a.short_term_memory=[];a._last_stage=None
        trace=self.trace;folder=self.folder
        class GUI:
            def set_status(self,text):trace.append(('status',text))
            def add_message(self,name,text):trace.append(('message',name,text))
            def timings(self,data):trace.append(('timings',data))
            def warmup_status(self,data):trace.append(('complete',data))
        class Voice:
            last_timings={'total_seconds':1.0}
            def synthesize(self,text,emotion):
                trace.append(('synthesize',text));p=folder/'voice.wav';sf.write(p,np.ones(1600,dtype=np.float32)*.01,16000);return p
            def transcribe(self,audio):trace.append(('transcribe',str(audio)));return 'Привет'
        a.gui=GUI();a.voice=Voice();a.recall_memories=lambda text:trace.append(('recall',text)) or ''
        a.get_ollama_response=lambda *args,**kwargs:dict(ok=True,reply='[soft] Привет! Как настроение сегодня?')
    def playback(self):
        return patch.multiple('assistant.sd',play=lambda *args:self.trace.append(('play',)),wait=lambda:self.trace.append(('wait',)),check_input_settings=lambda **kwargs:self.trace.append(('input_check',)))
    def test_all_stages_before_complete_and_no_fake_memory(self):
        with self.playback():self.assertTrue(self.a.startup_warmup())
        kinds=[row[0] for row in self.trace]
        self.assertLess(kinds.index('synthesize'),kinds.index('transcribe'));self.assertLess(kinds.index('transcribe'),kinds.index('play'));self.assertLess(kinds.index('wait'),kinds.index('complete'))
        self.assertEqual(self.a.memory.stats(),dict(facts=0,episodes=0,summaries=0))
        self.assertEqual(len(self.a.memory.recent_greetings()),1)
        self.assertEqual(self.a.short_term_memory[0]['role'],'assistant')
    def test_duplicate_greeting_is_regenerated(self):
        self.a.memory.remember_greeting('Привет! Как настроение сегодня?','old')
        values=iter(['[neutral] Привет! Как настроение сегодня?','[soft] Рада тебя видеть. Чем займёмся?'])
        self.a.get_ollama_response=lambda *args,**kwargs:dict(ok=True,reply=next(values))
        with self.playback():self.assertTrue(self.a.startup_warmup())
        self.assertEqual(self.a.memory.recent_greetings()[-1]['text'],'Рада тебя видеть. Чем займёмся?')
    def test_cancel_during_synthesis_never_plays_or_completes(self):
        old=self.a.voice.synthesize
        def cancel(*args):p=old(*args);self.a.stop_event.set();return p
        self.a.voice.synthesize=cancel
        with self.playback():self.assertFalse(self.a.startup_warmup())
        self.assertNotIn('play',[r[0] for r in self.trace]);self.assertFalse(self.a.memory.recent_greetings())
    def test_model_error_cannot_pass_as_healthy_greeting(self):
        self.a.get_ollama_response=lambda *args,**kwargs:dict(ok=False,reply='Ошибка')
        with self.assertRaises(RuntimeError),self.playback():self.a.startup_warmup()
        self.assertNotIn('complete',[r[0] for r in self.trace])
    def test_asr_error_cannot_report_ready(self):
        self.a.voice.transcribe=lambda audio:''
        with self.assertRaises(RuntimeError),self.playback():self.a.startup_warmup()
        self.assertNotIn('play',[r[0] for r in self.trace])
    def test_silent_audio_cannot_complete(self):
        def silent(*args):p=self.folder/'silent.wav';sf.write(p,np.zeros(1600),16000);return p
        self.a.voice.synthesize=silent
        with self.assertRaises(RuntimeError),self.playback():self.a.startup_warmup()
        self.assertNotIn('complete',[r[0] for r in self.trace])
    def test_playback_error_cannot_complete(self):
        with self.playback(),patch('assistant.sd.play',side_effect=RuntimeError('device unavailable')),self.assertRaises(RuntimeError):self.a.startup_warmup()
        self.assertFalse(self.a.memory.recent_greetings());self.assertNotIn('complete',[r[0] for r in self.trace])
    def test_text_only_mode_skips_asr_and_microphone(self):
        self.a.microphone=False
        with self.playback():self.assertTrue(self.a.startup_warmup())
        self.assertNotIn('transcribe',[r[0] for r in self.trace]);self.assertNotIn('input_check',[r[0] for r in self.trace])
    def test_recent_greetings_persist_and_are_bounded(self):
        for i in range(12):self.a.memory.remember_greeting('Привет '+str(i),'s')
        again=MemoryStore(self.a.memory.path);self.assertEqual(len(again.recent_greetings()),8);self.assertEqual(again.recent_greetings()[0]['text'],'Привет 4')

class EngineGateTests(unittest.TestCase):
    def run_engine(self,fail=False):
        import launcher_engine
        from launcher_core import History
        folder=Path(tempfile.mkdtemp(prefix='engine_gate_',dir=WORK));sid=History(folder).create('qwen',False);trace=[]
        class Voice:
            def __init__(self,backend):pass
            def close(self):trace.append('closed')
        class Assistant:
            def __init__(self,gui,**kwargs):self.gui=gui
            def startup_warmup(self):
                trace.append('warmup')
                if fail:raise RuntimeError('test warmup failed')
                self.gui.add_message('Мита','Привет из теста');self.gui.warmup_status(dict(seconds=1));return True
            def run_cycle(self):trace.append('cycle')
            def release_llm(self):trace.append('llm_released')
        output=io.StringIO()
        with patch.dict(sys.modules,{'voice_router':types.SimpleNamespace(VoiceRouter=Voice),'assistant':types.SimpleNamespace(MitaAssistant=Assistant)}),patch.object(sys,'argv',['launcher_engine','--tts','qwen','--session',sid,'--no-microphone','--history-dir',str(folder)]),patch('launcher_engine.threading.Thread'),patch('sys.stdout',output),patch('sys.stderr',io.StringIO()):launcher_engine.main()
        events=[json.loads(s[len('MITA_EVENT '):]) for s in output.getvalue().splitlines() if s.startswith('MITA_EVENT ')]
        return trace,events
    def test_ready_after_completed_warmup(self):
        trace,events=self.run_engine();kinds=[e['type'] for e in events]
        self.assertLess(kinds.index('warmup'),kinds.index('ready'));self.assertEqual(trace,['warmup','cycle','closed','llm_released'])
    def test_failed_warmup_never_emits_ready(self):
        trace,events=self.run_engine(True);self.assertNotIn('ready',[e['type'] for e in events]);self.assertIn('error',[e['type'] for e in events]);self.assertEqual(trace,['warmup','closed','llm_released'])

if __name__=='__main__':unittest.main(verbosity=2)
