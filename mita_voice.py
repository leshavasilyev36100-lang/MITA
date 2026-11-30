import json
import time
from pathlib import Path
from service_rpc import Worker
from asr_client import ASRWorker
from guard_crop import GUARD_TEXT, crop_guard
from speech_text import remove_laughter

BASE = Path(__file__).resolve().parent

class MitaVoice:
    def __init__(self):
        self.config = json.loads((BASE / 'voice_config.json').read_text(encoding='utf-8'))
        self.f5 = Worker('f5_service.py')
        self.speech = Worker('gpu_speech_worker.py')
        self.asr = ASRWorker()
        self.last_timings = {}

    def transcribe(self, audio):
        result = self.asr.call({'op': 'transcribe', 'audio': str(audio)})
        print(f"[Whisper GPU] {result['seconds']:.2f} с")
        return result['result']

    def synthesize(self, text, emotion='neutral', use_rvc=None):
        text = remove_laughter(text) or "Угу."
        profile = self.config['references'].get(emotion, self.config['references']['neutral'])
        ref = BASE / profile['audio']
        if not ref.is_file() or not profile['text'].strip():
            raise RuntimeError('Укажите запись и её точный текст в voice_config.json')
        (BASE / 'temp').mkdir(exist_ok=True)
        (BASE / 'output').mkdir(exist_ok=True)
        raw = BASE / 'temp/f5_raw.wav'
        start = time.monotonic()
        guarded = self.config.get('protect_last_word', True)
        self.last_timings = {'f5': 0.0, 'alignment': 0.0}
        for attempt in range(2):
            result = self.f5.call(dict(ref_audio=str(ref), ref_text=profile['text'], text=text,
                output=str(raw), steps=self.config.get('steps', 32),
                speed=self.config.get('speed', .8) * (1.0 if attempt == 0 else .9),
                ending_budget=self.config.get('ending_budget', .45),
                guard_phrase=GUARD_TEXT if guarded else '', seed=42+attempt))
            self.last_timings['f5'] += result['seconds']
            if not guarded:
                break
            alignment = self.speech.call({'op':'align_words', 'audio':str(raw)})
            self.last_timings['alignment'] += alignment['seconds']
            import soundfile as sf
            audio, sr = sf.read(raw, dtype='float32')
            try:
                cropped, cut = crop_guard(audio, sr, alignment['result'])
            except ValueError:
                if attempt == 0:
                    continue
                raise
            sf.write(raw, cropped, sr)
            print(f'[Голос] Защитный контекст удалён в {cut:.2f} с')
            break
        enabled = self.config.get('rvc_enabled', True) if use_rvc is None else use_rvc
        final = raw
        if enabled:
            final = BASE / 'output/mita_f5.wav'
            result = self.speech.call({'op': 'rvc', 'audio': str(raw), 'output': str(final)})
            self.last_timings['rvc'] = result['seconds']
        self.last_timings['total'] = time.monotonic() - start
        print('[Голос GPU]', self.last_timings)
        return final

    def close(self):
        self.f5.close()
        self.speech.close()
        self.asr.close()

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--text', default='Привет! Я очень рада тебя видеть. Как прошёл твой день?')
    parser.add_argument('--emotion', default='neutral')
    parser.add_argument('--no-rvc', action='store_true')
    args = parser.parse_args()
    voice = MitaVoice()
    try:
        print(voice.synthesize(args.text, args.emotion, False if args.no_rvc else None))
    finally:
        voice.close()
