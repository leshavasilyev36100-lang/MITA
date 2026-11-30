import sys,unittest,threading,queue
from unittest.mock import Mock
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from dialogue_timer import timer_text
from dialogue_policy import DialogueWindow
from assistant import MitaAssistant

class TimerTests(unittest.TestCase):
    def text(self,**changes):
        args=dict(active=True,microphone=True,ready=True,enabled=True,deadline=130,status='В фоне',now=100)
        args.update(changes);return timer_text(**args)
    def test_countdown_and_expiration(self):
        self.assertIn('30 с',self.text()[0]);self.assertIn('1 с',self.text(now=129.5)[0])
        self.assertFalse(self.text(now=130)[1]);self.assertIn('Фоновый',self.text(now=130)[0])
    def test_no_countdown_while_generating_or_speaking(self):
        for status in ('Формирую ответ','Создаю озвучку','Мита говорит'):
            text,opened=self.text(status=status);self.assertFalse(opened);self.assertIn('после окончания озвучки',text)
    def test_disabled_stopped_warmup_and_text(self):
        for data in (dict(active=False),dict(ready=False),dict(enabled=False),dict(microphone=False),dict(deadline=None)):
            self.assertFalse(self.text(**data)[1])
    def test_authoritative_deadline_and_settings(self):
        now=[100.];a=MitaAssistant.__new__(MitaAssistant);a.gui=Mock();a.dialogue=DialogueWindow(True,20,clock=lambda:now[0])
        a.emit_dialogue_state();self.assertIsNone(a.gui.dialogue_state.call_args.args[0]['deadline'])
        now[0]=150;a.dialogue.after_reply();a.emit_dialogue_state()
        self.assertEqual(a.gui.dialogue_state.call_args.args[0]['deadline'],170)
        a.emit_dialogue_state();self.assertEqual(a.gui.dialogue_state.call_count,2)
        a.dialogue.configure(True,40);a.emit_dialogue_state();self.assertEqual(a.gui.dialogue_state.call_args.args[0]['deadline'],190)
        a.dialogue.configure(False,40);a.emit_dialogue_state();self.assertIsNone(a.gui.dialogue_state.call_args.args[0]['deadline'])

if __name__=='__main__':unittest.main(verbosity=2)
