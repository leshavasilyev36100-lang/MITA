"""ASR worker selection with a visible fallback to the previous recognizer."""
import json
from service_rpc import BASE, Worker

class ASRWorker:
    def __init__(self):
        path = BASE / 'asr_runtime.json'
        settings = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        self.backend = settings.get('backend', 'legacy')
        if self.backend not in ('faster', 'legacy'):
            raise ValueError('Unknown ASR backend')
        self.worker = (Worker('faster_asr_service.py', python=BASE/'venv_asr/Scripts/python.exe')
            if self.backend == 'faster' else Worker('gpu_speech_worker.py'))

    @property
    def process(self):
        return self.worker.process

    def call(self, request):
        if request.get('op') == 'park' and self.backend == 'legacy':
            return dict(ok=True,result='already parked',seconds=0.)
        try:
            return self.worker.call(request)
        except Exception as error:
            if self.backend != 'faster' or request.get('op') != 'transcribe':
                raise
            print('[ASR] faster-whisper недоступен; возвращаю прежний Whisper: '+str(error), flush=True)
            self.worker.close()
            self.backend = 'legacy'
            self.worker = Worker('gpu_speech_worker.py')
            return self.worker.call(request)

    def prepare_for_llm(self):
        if self.backend != 'faster' or self.process is None or self.process.poll() is not None:
            return
        from llm_runtime import selected_model
        if selected_model() == 'qwen2.5:14b':
            self.call({'op':'park'})

    def close(self):
        self.worker.close()
