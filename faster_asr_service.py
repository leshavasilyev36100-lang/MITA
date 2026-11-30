"""Persistent GPU Whisper Small; independent of F5 word alignment and RVC."""
from service_rpc import BASE, serve
import json, os

class FasterSpeech:
    def __init__(self):
        import torch
        from pathlib import Path
        dll = str(Path(torch.__file__).parent / 'lib')
        os.environ['PATH'] = dll + os.pathsep + os.environ.get('PATH', '')
        self.dll_handle = os.add_dll_directory(dll)
        from faster_whisper import WhisperModel
        self.torch = torch
        settings = json.loads((BASE / 'asr_runtime.json').read_text(encoding='utf-8'))
        self.beam = settings.get('beam_size', 5)
        if isinstance(self.beam, bool) or self.beam not in (1, 5):
            raise ValueError('ASR beam_size must be 1 or 5')
        self.resident = bool(settings.get('keep_on_gpu', True))
        self.model = WhisperModel(str(BASE / 'models/faster_whisper_small'),
            device='cuda', compute_type='float16', cpu_threads=4,
            num_workers=1, local_files_only=True)

    def park(self):
        if self.model.model.model_is_loaded:
            self.model.model.unload_model(to_cpu=True)

    def __call__(self, request):
        if request['op'] == 'park':
            self.park()
            return 'parked'
        if request['op'] == 'status':
            free,total = self.torch.cuda.mem_get_info()
            return dict(loaded=self.model.model.model_is_loaded,
                free_bytes=free,total_bytes=total,beam_size=self.beam)
        if request['op'] != 'transcribe':
            raise ValueError('Expected transcribe, park or status')
        if not self.model.model.model_is_loaded:
            self.model.model.load_model(keep_cache=True)
        try:
            segments, _ = self.model.transcribe(request['audio'], language='ru',
                beam_size=self.beam, best_of=5, word_timestamps=False,
                vad_filter=False, temperature=(0., .2, .4, .6, .8, 1.))
            return ''.join(segment.text for segment in segments).strip()
        finally:
            # Leave room for voice/LLM; the next request can reload CPU weights.
            free,_ = self.torch.cuda.mem_get_info()
            if not self.resident or free < 1024 * 1024 * 1024:
                self.park()

if __name__ == '__main__':
    serve(FasterSpeech, 'faster_asr_service.log')
