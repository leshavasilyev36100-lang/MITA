import sys,tempfile,asyncio,unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
_root=__import__('pathlib').Path(__file__).resolve().parents[1]
sys.path[:0]=[str(_root),str(_root/'vendor_edge')]
import edge_tts
from edge_tts.exceptions import NoAudioReceived
from edge_synthesis import save_edge_audio

class RetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_keeps_voice_and_discards_partial(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'audio.mp3';path.write_bytes(b'old');calls=[]
            async def save(target):
                calls.append(target);Path(target).write_bytes(b'partial')
                if len(calls)<3:raise NoAudioReceived('test')
                Path(target).write_bytes(b'complete')
            with patch('edge_tts.Communicate') as communicate,patch('edge_synthesis.asyncio.sleep',new_callable=AsyncMock):
                communicate.return_value.save.side_effect=save
                await save_edge_audio('Привет',path)
                self.assertEqual(len(calls),3)
                communicate.assert_called_with('Привет','ru-RU-SvetlanaNeural',rate='+10%',pitch='+85Hz')
            self.assertEqual(path.read_bytes(),b'complete');self.assertFalse(Path(str(path)+'.part').exists())
    async def test_exhausted_and_no_partial_left(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'audio.mp3'
            with patch('edge_tts.Communicate') as communicate,patch('edge_synthesis.asyncio.sleep',new_callable=AsyncMock):
                communicate.return_value.save=AsyncMock(side_effect=NoAudioReceived('test'))
                with self.assertRaisesRegex(RuntimeError,'3 попыток'):await save_edge_audio('Привет',path)
                self.assertEqual(communicate.call_count,3)
            self.assertFalse(path.exists());self.assertFalse(Path(str(path)+'.part').exists())
    async def test_bad_parameters_not_retried(self):
        with patch('edge_tts.Communicate',side_effect=ValueError('bad')) as communicate:
            with self.assertRaises(ValueError):await save_edge_audio('Привет',Path('unused.mp3'))
            self.assertEqual(communicate.call_count,1)

if __name__=='__main__':unittest.main(verbosity=2)
