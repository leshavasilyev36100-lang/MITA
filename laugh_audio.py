import math
from pathlib import Path
import re
import time
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

BASE = Path(__file__).resolve().parent

def extract_chuckle(text):
    """Read a leading performance cue or a written laugh, including mixed scripts."""
    cue = re.match(r'^\s*\[(?:смешок|chuckle|laugh)\]\s*', text, re.I)
    if cue:
        cleaned, _ = extract_chuckle(text[cue.end():])
        return cleaned, True
    first = re.match(r'^\s*([а-яёa-z-]+)(?=$|[\s,.!?:;…])', text, re.I)
    if first:
        token = first.group(1).lower().translate(str.maketrans({'a':'а','h':'х','x':'х','e':'е'})).replace('-', '')
        if re.fullmatch(r'а?(?:ха){2,8}|(?:хе){2,8}|(?:хи){2,8}', token):
            return text[first.end():].lstrip(' \t\r\n,.!?:;…'), True
    return text, False

class ChuckleMixer:
    def __init__(self, config):
        self.config = config
        self.last_played = -float('inf')
        self.last_index = -1

    def mix(self, speech_path):
        clips = [BASE / name for name in self.config.get('chuckle_clips', [])]
        clips = [path for path in clips if path.is_file()]
        cooldown = self.config.get('chuckle_cooldown_seconds', 45)
        if (not clips or not self.config.get('chuckle_enabled', True)
                or time.monotonic() - self.last_played < cooldown):
            return speech_path
        if speech_path is None:
            sr = 24000
            speech = np.zeros(0, dtype='float32')
        else:
            speech, sr = sf.read(speech_path, dtype='float32', always_2d=True)
            speech = speech.mean(axis=1)
        self.last_index = (self.last_index + 1) % len(clips)
        chuckle, source_sr = sf.read(clips[self.last_index], dtype='float32', always_2d=True)
        chuckle = chuckle.mean(axis=1)
        divisor = math.gcd(sr, source_sr)
        if sr != source_sr:
            chuckle = resample_poly(chuckle, sr // divisor, source_sr // divisor)
        laugh_rms = max(1e-6, float(np.sqrt(np.mean(chuckle**2))))
        speech_rms = float(np.sqrt(np.mean(speech**2))) if len(speech) else .05
        chuckle *= min(1.2, max(.35, speech_rms * .8 / laugh_rms))
        peak = float(np.max(np.abs(chuckle)))
        if peak > .9:
            chuckle *= .9 / peak
        fade = min(round(sr * .005), len(chuckle) // 2)
        if fade:
            chuckle[:fade] *= np.linspace(0, 1, fade)
            chuckle[-fade:] *= np.linspace(1, 0, fade)
        combined = np.concatenate([chuckle, np.zeros(round(sr*.12)), speech])
        output = BASE / 'output/mita_with_chuckle.wav'
        sf.write(output, combined, sr)
        self.last_played = time.monotonic()
        return output
