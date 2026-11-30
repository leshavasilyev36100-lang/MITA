import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import numpy as np
from qwen_voice import QwenVoice
from voice_router import VoiceRouter

class GuardTests(unittest.TestCase):
    def check(self,free,expected):
        v=QwenVoice.__new__(QwenVoice);v.qwen=Mock();v.rvc=Mock();v.rvc.process=None
        v.qwen.call.side_effect=[dict(seconds=1,result=dict(synthesis_seconds=1,audio_seconds=1)),dict(result=dict(free_bytes=free)),dict(result='parked')]
        v.rvc.call.return_value=dict(seconds=.5)
        with tempfile.TemporaryDirectory() as d,patch('qwen_voice.BASE',Path(d)),patch('llm_runtime.keep_qwen_on_gpu',return_value=True),patch('soundfile.read',return_value=(np.ones(1600,dtype=np.float32)*.1,16000)):
            v.synthesize('Привет')
        parks=[c for c in v.qwen.call.call_args_list if c.args[0].get('op')=='park']
        self.assertEqual(bool(parks),expected);self.assertEqual(v.last_timings['parked_for_rvc'],expected)
    def test_enough_memory_keeps_voice_resident(self):self.check(2*1024**3,False)
    def test_low_memory_falls_back_to_cpu(self):self.check(512*1024**2,True)
    def test_prepare_llm_keeps_qwen_but_parks_rvc(self):
        v=VoiceRouter.__new__(VoiceRouter);v.backend='qwen';v.engine=Mock();v.engine.rvc.process.poll.return_value=None
        with patch('llm_runtime.keep_qwen_on_gpu',return_value=True):v.prepare_for_llm()
        v.engine.rvc.call.assert_called_once_with(dict(op='park'));v.engine.qwen.call.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
