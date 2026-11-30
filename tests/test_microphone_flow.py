import sys,unittest,tempfile,threading,queue,io,json
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import numpy as np
from assistant import MitaAssistant,has_wake_word
from mita_memory import MemoryStore
WORK=Path(__file__).resolve().parent

class MicrophoneTests(unittest.TestCase):
    def assistant(self,strict=False):
        a=MitaAssistant.__new__(MitaAssistant);a.stop_event=threading.Event();a.text_input=queue.Queue();a.microphone=True;a.require_wake_word=strict;a._last_stage=None;a.short_term_memory=[];a.session_id='test';a.memory_collection=None;a.chroma_error=''
        folder=Path(tempfile.mkdtemp(prefix='mic_test_',dir=WORK));a.memory=MemoryStore(folder/'memory.sqlite3')
        a.gui=Mock();a.recall_memories=Mock(return_value='');a.get_ollama_response=Mock(return_value=dict(reply='Давай поговорим.',emotion='neutral'))
        a.record_voice_auto=Mock(return_value=True);a.generate_and_play=Mock(side_effect=lambda *args:a.stop_event.set())
        a.voice=Mock();return a
    def test_active_conversation_accepts_phrase_without_name(self):
        a=self.assistant();a.voice.transcribe.return_value='Мне этот фильм кажется слишком старым.'
        with patch('sys.stdout',io.StringIO()):a.run_cycle()
        self.assertEqual(a.get_ollama_response.call_count,1);self.assertEqual(a.memory.stats()['episodes'],1)
        self.assertIn(('Ты','Мне этот фильм кажется слишком старым.'),[tuple(c.args) for c in a.gui.add_message.call_args_list])
    def test_optional_filter_explains_skip_and_accepts_next_addressed_phrase(self):
        a=self.assistant(True);a.voice.transcribe.side_effect=['Обсудим фильм.','Мита, обсудим фильм.']
        output=io.StringIO()
        with patch('sys.stdout',output):a.run_cycle()
        self.assertEqual(a.voice.transcribe.call_count,2);self.assertEqual(a.get_ollama_response.call_count,1)
        self.assertEqual(a.memory.stats()['episodes'],1);self.assertIn('до фильтра',output.getvalue())
        self.assertTrue(any('Фраза пропущена' in str(c.args) for c in a.gui.add_message.call_args_list))
    def test_empty_result_is_explained(self):
        a=self.assistant();a.voice.transcribe.side_effect=['','Обсудим фильм.']
        with patch('sys.stdout',io.StringIO()):a.run_cycle()
        self.assertEqual(a.get_ollama_response.call_count,1)
        self.assertTrue(any('не удалось распознать' in str(c.args) for c in a.gui.add_message.call_args_list))
    def test_typed_text_bypasses_optional_wake_filter(self):
        a=self.assistant(True);a.text_input.put('Расскажи о фильме.')
        with patch('sys.stdout',io.StringIO()):a.run_cycle()
        a.voice.transcribe.assert_not_called();a.record_voice_auto.assert_not_called();a.get_ollama_response.assert_called_once()
    def capture(self,levels,stop=False,pending_text=False):
        a=self.assistant();a.record_voice_auto=MitaAssistant.record_voice_auto.__get__(a,MitaAssistant)
        if pending_text:a.text_input.put('Текст вместо записи')
        class Stream:
            def __init__(self,**kwargs):self.callback=kwargs['callback']
            def __enter__(self):
                for level in levels:self.callback(np.full((4000,1),level,dtype=np.int16),4000,None,False)
                if stop:a.stop_event.set()
                return self
            def __exit__(self,*args):pass
        saved=[]
        with patch('assistant.sd.InputStream',Stream),patch('assistant.wav.write',side_effect=lambda p,sr,data:saved.append(data.copy())),patch('sys.stdout',io.StringIO()):result=a.record_voice_auto()
        return result,saved
    def test_quiet_start_before_threshold_is_retained_once(self):
        levels=[100,300,900,3000,4000]+[0]*7
        result,saved=self.capture(levels);self.assertTrue(result)
        self.assertEqual(len(saved[0]),len(levels)*4000)
        self.assertEqual([int(saved[0][i*4000,0]) for i in range(5)],levels[:5])
    def test_preroll_is_bounded(self):
        result,saved=self.capture(list(range(1,21))+[3000]+[0]*7)
        self.assertTrue(result);self.assertEqual(len(saved[0]),11*4000)
        self.assertEqual([int(saved[0][i*4000,0]) for i in range(4)],[18,19,20,3000])
    def test_stop_does_not_save_fake_recording(self):
        result,saved=self.capture([],stop=True);self.assertFalse(result);self.assertFalse(saved)
    def test_text_interrupts_waiting_microphone(self):
        result,saved=self.capture([],pending_text=True);self.assertFalse(result);self.assertFalse(saved)
    def test_wake_word_does_not_match_imitation(self):
        self.assertTrue(has_wake_word('Мита, привет'));self.assertTrue(has_wake_word('Ямита одет'));self.assertTrue(has_wake_word('Mita!'))
        self.assertFalse(has_wake_word('Имитация работает'));self.assertFalse(has_wake_word('Привет'))
    def test_existing_settings_keep_background_wake_mode(self):
        import launcher_core
        folder=Path(tempfile.mkdtemp(prefix='mic_config_',dir=WORK));(folder/'launcher_config.json').write_text(json.dumps(dict(tts='edge',microphone=True)),encoding='utf-8')
        with patch.object(launcher_core,'BASE',folder):
            data=launcher_core.settings();self.assertTrue(data['require_wake_word']);self.assertEqual(data['tts'],'edge')
            data['require_wake_word']=False;launcher_core.save_settings(data);self.assertFalse(launcher_core.settings()['require_wake_word'])

if __name__=='__main__':unittest.main(verbosity=2)
