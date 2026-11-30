import sys,tempfile,json,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import llm_runtime
from conversation_style import wants_to_end
from assistant import MitaAssistant

class ModelTests(unittest.TestCase):
    def test_model_cannot_end_normal_turn_with_stray_marker(self):
        self.assertFalse(wants_to_end('Мита, назови мой любимый цвет.'))
        self.assertFalse(wants_to_end('Какой марки моя машина?'))
        self.assertFalse(wants_to_end('Почему ты говоришь пока?'))
        self.assertTrue(wants_to_end('Мита, пока!'))
        self.assertTrue(wants_to_end('Ладно, до встречи.'))
    def test_selection_preserves_gpu_policy_and_context(self):
        with tempfile.TemporaryDirectory() as folder,patch('llm_runtime.BASE',Path(folder)):
            p=Path(folder)/'llm_runtime.json';p.write_text(json.dumps(dict(num_ctx=4096,keep_alive='10m',keep_qwen_on_gpu=True)))
            llm_runtime.select_model('qwen3:8b-q4_K_M')
            self.assertEqual(llm_runtime.selected_model(),'qwen3:8b-q4_K_M')
            self.assertEqual(llm_runtime.llm_parameters(),(4096,'10m'));self.assertTrue(llm_runtime.keep_qwen_on_gpu())
    def test_qwen3_disables_thinking_and_unloads_session_model(self):
        a=MitaAssistant.__new__(MitaAssistant);a.llm_model='qwen3:8b-q4_K_M';a.voice=Mock();a.gui=Mock();a._last_stage=None
        response=Mock();response.json.return_value=dict(message=dict(content='[soft] Привет.'))
        with patch('assistant.requests.post',return_value=response) as post:
            a.get_ollama_response([dict(role='user',content='Привет')])
            payload=post.call_args.kwargs['json'];self.assertEqual(payload['model'],a.llm_model);self.assertIs(payload['think'],False)
            a.release_llm();self.assertEqual(post.call_args.kwargs['json']['model'],a.llm_model)
    def test_other_models_do_not_receive_thinking_parameter(self):
        a=MitaAssistant.__new__(MitaAssistant);a.llm_model='gemma3:4b-it-q4_K_M';a.voice=Mock();a.gui=Mock();a._last_stage=None
        response=Mock();response.json.return_value=dict(message=dict(content='Привет.'))
        with patch('assistant.requests.post',return_value=response) as post:
            a.get_ollama_response([dict(role='user',content='Привет')]);self.assertNotIn('think',post.call_args.kwargs['json'])

if __name__=='__main__':unittest.main(verbosity=2)
