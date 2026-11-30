"""Offline Silero v5.6 Russian on CUDA, loaded once per conversation."""
from service_rpc import BASE,serve

class SileroSpeech:
    def __init__(self):
        import torch
        torch.set_num_threads(1)
        if not torch.cuda.is_available():raise RuntimeError('Silero: CUDA недоступна')
        self.torch=torch;self.device='cuda';self.active=True
        self.model=torch.package.PackageImporter(str(BASE/'models/silero/v5_6_ru.pt')).load_pickle('tts_models','model')
        self.model.to(self.device)

    def __call__(self,request):
        if request.get('op')=='park':
            self.model.to('cpu');self.active=False;self.torch.cuda.empty_cache();return 'parked'
        if request.get('op')!='synthesize':raise ValueError('Expected synthesize')
        import time,soundfile as sf
        from pathlib import Path
        if not self.active:self.model.to(self.device);self.active=True
        start=time.perf_counter()
        with self.torch.inference_mode():
            audio=self.model.apply_tts(text=request['text'],speaker=request.get('speaker','xenia'),sample_rate=48000,put_accent=True,put_yo=True)
        data=audio.detach().cpu().numpy()
        output=Path(request['output']);output.parent.mkdir(parents=True,exist_ok=True)
        sf.write(output,data,48000)
        return dict(synthesis_seconds=time.perf_counter()-start,audio_seconds=len(data)/48000,speaker=request.get('speaker','xenia'))

if __name__=='__main__':serve(SileroSpeech,'silero_service.log')
