import sys,unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from assistant import MitaAssistant
from llm_runtime import llm_parameters

class RuntimeTests(unittest.TestCase):
    def assistant(self):
        a=MitaAssistant.__new__(MitaAssistant);a.gui=Mock();a.voice=Mock();a._last_stage=None
        return a
    def test_same_model_resident_with_allowed_context(self):
        a=self.assistant();response=Mock();response.json.return_value=dict(message=dict(content='[soft] Я здесь.'),load_duration=1,prompt_eval_count=2500)
        with patch('assistant.requests.post',return_value=response) as post:
            result=a.get_ollama_response([dict(role='user',content='Привет')])
        payload=post.call_args.kwargs['json']
        self.assertEqual(payload['model'],'qwen2.5:14b');self.assertEqual(payload['keep_alive'],'10m')
        self.assertEqual(payload['options'],dict(num_ctx=4096,num_predict=240));self.assertTrue(result['ok'])
        a.voice.prepare_for_llm.assert_called_once()
    def test_release_only_after_use(self):
        a=self.assistant()
        with patch('assistant.requests.post') as post:
            a.release_llm();post.assert_not_called()
            a._llm_used=True;a.release_llm()
            self.assertEqual(post.call_args.kwargs['json'],dict(model='qwen2.5:14b',keep_alive=0))
            self.assertFalse(a._llm_used)
    def test_failed_unload_does_not_mask_shutdown(self):
        a=self.assistant();a._llm_used=True
        with patch('assistant.requests.post',side_effect=RuntimeError('offline')):a.release_llm()

if __name__=='__main__':unittest.main(verbosity=2)
