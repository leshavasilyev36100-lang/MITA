from service_rpc import BASE, serve

class Speech:
    def __init__(self):
        import sys
        import torch
        import torchaudio
        # Load the modern CUDA stack first, then reuse installed legacy RVC
        # dependencies in this isolated process only. F5 uses its own process.
        import numpy, scipy, soundfile
        sys.path.insert(0, str(BASE / 'venv/Lib/site-packages'))
        original = torch.load
        def trusted_load(path, *args, **kwargs):
            from pathlib import Path
            name = getattr(path, 'name', path)
            try:
                resolved = Path(name).resolve()
                trusted = any(resolved.is_relative_to(root) for root in
                              [BASE / 'models', BASE / 'venv/Lib/site-packages/rvc_python'])
            except TypeError:
                trusted = False
            if trusted:
                kwargs.setdefault('weights_only', False)
            return original(path, *args, **kwargs)
        torch.load = trusted_load
        self.torch = torch
        self.whisper = None
        self.rvc = None
        self.device = 'cuda:0'
        (torch.ones(4, device=self.device) + 1).sum().item()

    def rvc_modules(self):
        if self.rvc is None:
            return []
        vc = self.rvc.vc
        modules = [vc.net_g, vc.hubert_model]
        rmvpe = getattr(vc.pipeline, 'model_rmvpe', None)
        if rmvpe is not None:
            modules += [rmvpe.model, rmvpe.mel_extractor]
        return [m for m in modules if m is not None]

    def park(self):
        if self.whisper is not None:
            self.whisper.cpu()
        for module in self.rvc_modules():
            module.cpu()
        self.torch.cuda.empty_cache()

    def __call__(self, request):
        try:
            if request['op'] in ('transcribe', 'align_words'):
                import whisper
                if self.whisper is None:
                    self.whisper = whisper.load_model('small', device=self.device)
                else:
                    self.whisper.to(self.device)
                result = self.whisper.transcribe(request['audio'], language='ru', fp16=True,
                    word_timestamps=request['op'] == 'align_words')
                if request['op'] == 'align_words':
                    return [word for segment in result['segments'] for word in segment.get('words', [])]
                return result['text'].strip()
            if request['op'] == 'rvc':
                if self.rvc is None:
                    from rvc_python.infer import RVCInference
                    self.rvc = RVCInference(device=self.device)
                    self.rvc.load_model(str(BASE / 'models/Mita.pth'),
                                        index_path=str(BASE / 'models/Mita.index'))
                    self.rvc.set_params(f0method='rmvpe', f0up_key=0, protect=.33)
                for module in self.rvc_modules():
                    module.to(self.device)
                self.rvc.infer_file(request['audio'], request['output'])
                import soundfile as sf
                import numpy as np
                audio, sr = sf.read(request['output'])
                if not len(audio) or not np.isfinite(audio).all():
                    raise RuntimeError('RVC вернул некорректное аудио')
                return request['output']
            raise ValueError('Unknown operation')
        finally:
            self.park()

if __name__ == '__main__':
    serve(Speech, 'gpu_speech.log')
