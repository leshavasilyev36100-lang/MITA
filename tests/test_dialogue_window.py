import sys,unittest,tempfile,threading,queue,io
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from dialogue_policy import DialogueWindow
from launcher_core import audio_parameters
from assistant import MitaAssistant
from mita_memory import MemoryStore
WORK=Path(__file__).resolve().parent

class Clock:
    value=100.
    def __call__(self):return self.value

class WindowTests(unittest.TestCase):
    def setUp(self):self.clock=Clock();self.gate=DialogueWindow(True,30,self.clock)
    def test_greeting_does_not_open_window(self):self.assertFalse(self.gate.accepts(100));self.assertEqual(self.gate.remaining(),0)
    def test_window_starts_at_completed_reply(self):
        self.gate.after_reply();self.clock.value=110;self.assertEqual(self.gate.remaining(),20);self.assertTrue(self.gate.accepts(129));self.assertFalse(self.gate.accepts(131))
    def test_long_phrase_started_in_time_is_not_rejected_by_late_asr(self):
        self.gate.after_reply();self.clock.value=180;self.assertTrue(self.gate.accepts(129.5));self.assertFalse(self.gate.accepts(131))
    def test_each_completed_reply_restarts_window(self):
        self.gate.after_reply();self.clock.value=125;self.gate.after_reply();self.clock.value=145;self.assertEqual(self.gate.remaining(),10)
    def test_disable_requires_name_immediately(self):
        self.gate.after_reply();self.gate.configure(False,30);self.assertFalse(self.gate.accepts(101));self.gate.configure(True,30);self.assertFalse(self.gate.accepts(101))
    def test_adjust_duration_does_not_start_new_countdown(self):
        self.gate.after_reply();self.clock.value=110;self.gate.configure(True,60);self.assertEqual(self.gate.remaining(),50)
    def test_saving_unchanged_timer_does_not_invalidate_started_phrase(self):
        self.gate.after_reply();self.clock.value=180;self.gate.configure(True,30);self.assertTrue(self.gate.accepts(129))
    def test_settings_validation(self):
        self.assertEqual(audio_parameters({})['mic_threshold'],2000)
        for data in ({'mic_threshold':0},{'mic_threshold':32768},{'dialogue_seconds':4},{'dialogue_seconds':121},{'mic_threshold':'wrong'}):
            with self.assertRaises(ValueError):audio_parameters(data)

class FlowTests(unittest.TestCase):
    def assistant(self,enabled=True):
        a=MitaAssistant.__new__(MitaAssistant);a.stop_event=threading.Event();a.text_input=queue.Queue();a.settings_updates=queue.Queue();a.microphone=True;a.require_wake_word=True;a._last_stage=None;a.short_term_memory=[];a.session_id='test';a.memory_collection=None;a.chroma_error=''
        folder=Path(tempfile.mkdtemp(prefix='dialog_test_',dir=WORK));a.memory=MemoryStore(folder/'memory.sqlite3')
        a.audio_settings=audio_parameters(dict(short_dialogue=enabled));a.clock=Clock();a.dialogue=DialogueWindow(enabled,30,a.clock)
        a.gui=Mock();a.recall_memories=Mock(return_value='');a.get_ollama_response=Mock(return_value=dict(reply='Хорошо.',emotion='neutral'));a.voice=Mock()
        return a
    def test_followup_without_name_after_actual_reply(self):
        a=self.assistant();phrases=iter(['Мита, привет','Расскажи ещё'])
        def record():a._utterance_started_at=a.clock.value;return True
        a.record_voice_auto=record;a.voice.transcribe.side_effect=lambda p:next(phrases)
        replies=[]
        def play(*args):
            replies.append(1);a.clock.value+=10
            if len(replies)==2:a.stop_event.set()
            return True
        a.generate_and_play=play
        with patch('sys.stdout',io.StringIO()):a.run_cycle()
        self.assertEqual(a.get_ollama_response.call_count,2)
    def test_disabled_mode_rejects_followup_without_name(self):
        a=self.assistant(False);a.voice.transcribe.side_effect=['Без имени','Мита, привет']
        a.record_voice_auto=Mock(side_effect=lambda:setattr(a,'_utterance_started_at',100) or True)
        a.generate_and_play=lambda *args:a.stop_event.set() or True
        with patch('sys.stdout',io.StringIO()):a.run_cycle()
        self.assertEqual(a.get_ollama_response.call_count,1)
    def test_slow_asr_uses_recording_start_time(self):
        a=self.assistant();a.dialogue.after_reply()
        a.record_voice_auto=Mock(side_effect=lambda:setattr(a,'_utterance_started_at',129) or True)
        def decode(*args):a.clock.value=200;return 'Расскажи ещё'
        a.voice.transcribe=decode;a.generate_and_play=lambda *args:a.stop_event.set() or True
        with patch('sys.stdout',io.StringIO()):a.run_cycle()
        a.get_ollama_response.assert_called_once()
    def test_configured_threshold_reaches_recorder(self):
        import numpy as np
        a=self.assistant();a.audio_settings['mic_threshold']=800
        class Stream:
            def __init__(self,**kwargs):self.callback=kwargs['callback']
            def __enter__(self):
                for level in [700,1000]+[0]*7+[3000]+[0]*7:self.callback(np.full((4000,1),level,dtype=np.int16),4000,None,False)
                return self
            def __exit__(self,*args):pass
        output=[];watchdog=threading.Timer(2,a.stop_event.set);watchdog.start()
        try:
            with patch('assistant.sd.InputStream',Stream),patch('assistant.wav.write',side_effect=lambda p,sr,data:output.append(data.copy())),patch('sys.stdout',io.StringIO()):self.assertTrue(a.record_voice_auto())
        finally:watchdog.cancel()
        self.assertEqual(int(output[0][0,0]),700);self.assertEqual(len(output[0]),9*4000)
    def test_runtime_settings_take_effect_without_new_session(self):
        a=self.assistant();a.dialogue.after_reply();a.settings_updates.put(dict(mic_threshold=800,short_dialogue=False,dialogue_seconds=45));a.apply_runtime_settings()
        self.assertEqual(a.audio_settings['mic_threshold'],800);self.assertFalse(a.dialogue.accepts(101));self.assertTrue(a.require_wake_word)
    def test_playback_wait_precedes_success(self):
        a=self.assistant();a.voice.synthesize.return_value='fake.wav';a.voice.last_timings={};order=[]
        with patch('assistant.wav.read',return_value=(16000,[0,1])),patch('assistant.sd.play',side_effect=lambda *args:order.append('play')),patch('assistant.sd.wait',side_effect=lambda:order.append('wait')),patch('sys.stdout',io.StringIO()):
            result=a.generate_and_play('Привет')
        self.assertTrue(result);self.assertEqual(order,['play','wait'])

if __name__=='__main__':unittest.main(verbosity=2)
