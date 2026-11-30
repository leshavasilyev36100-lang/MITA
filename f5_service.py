import os
import re
from service_rpc import BASE, serve
os.environ.setdefault('HF_HOME', str(BASE / 'models/hf_cache'))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

class F5:
    def __init__(self):
        import torch
        import torchaudio
        import soundfile as sf
        def load_audio(path, *args, **kwargs):
            audio, sr = sf.read(path, dtype='float32', always_2d=True)
            return torch.from_numpy(audio.T.copy()), sr
        torchaudio.load = load_audio
        from f5_tts.api import F5TTS
        self.torch = torch
        self.model = F5TTS(model='F5TTS_v1_Base',
            ckpt_file=str(BASE / 'models/f5_russian/model.safetensors'),
            vocab_file=str(BASE / 'models/f5_russian/vocab.txt'), device='cuda',
            hf_cache_dir=str(BASE / 'models/hf_cache'))
        self.park()

    def park(self):
        self.model.ema_model.cpu()
        self.model.vocoder.cpu()
        self.torch.cuda.empty_cache()

    def __call__(self, request):
        try:
            self.model.ema_model.to('cuda')
            self.model.vocoder.to('cuda')
            import numpy as np
            import soundfile as sf
            from audio_edges import trim_outer_silence
            from f5_tts.infer.utils_infer import preprocess_ref_audio_text
            reference, reference_text = preprocess_ref_audio_text(
                request['ref_audio'], request['ref_text'])
            reference_seconds = sf.info(reference).duration
            # Match F5's reference length accounting, then reserve extra time
            # inside generation: padding an already truncated WAV cannot restore words.
            duration_text = reference_text
            if len(duration_text[-1].encode('utf-8')) == 1:
                duration_text += ' '
            speed = float(request.get('speed', .8))
            if not .3 <= speed <= 2:
                raise ValueError('speed must be between 0.3 and 2')
            chunks = []
            # Keep adjacent sentences together so the end of every sentence is
            # not also the end of a separate diffusion generation.
            current = ''
            for word in request['text'].split():
                if current and len(current) + len(word) + 1 > 110:
                    chunks.append(current)
                    current = ''
                current = (current + ' ' + word).strip()
            if current:
                chunks.append(current)
            if not chunks:
                raise ValueError('Нет текста для озвучки')
            guard_phrase = request.get('guard_phrase', '')
            if guard_phrase:
                if chunks[-1][-1] not in '.!?…':
                    chunks[-1] += '.'
                chunks[-1] += ' ' + guard_phrase
            waves = []
            sample_rate = self.model.target_sample_rate
            for chunk in chunks:
                duration = reference_seconds + (reference_seconds * len(chunk.encode('utf-8'))
                    / len(duration_text.encode('utf-8')) / speed)
                duration += float(request.get('ending_budget', .45))
                wave, sample_rate, _ = self.model.infer(
                    ref_file=reference, ref_text=reference_text, gen_text=chunk,
                    nfe_step=request.get('steps', 32), speed=speed,
                    fix_duration=duration, cross_fade_duration=0,
                    seed=request.get('seed', 42))
                wave = trim_outer_silence(wave, sample_rate)
                if waves:
                    waves.append(np.zeros(int(sample_rate * .12), dtype=wave.dtype))
                waves.append(wave)
            # Preserve the last sound through RVC and the playback device buffer.
            waves.append(np.zeros(int(sample_rate * .35), dtype=waves[0].dtype))
            sf.write(request['output'], np.concatenate(waves), sample_rate)
            return request['output']
        finally:
            self.park()

if __name__ == '__main__':
    serve(F5, 'f5_service.log')
