import re
import numpy as np

GUARD_TEXT = 'А теперь пауза.'

def crop_guard(audio, sample_rate, words):
    normalized = [re.sub(r'[^а-яё]', '', w['word'].lower()) for w in words]
    matches = [i for i in range(1, len(words)-2)
               if normalized[i:i+3] == ['а', 'теперь', 'пауза']]
    if not matches:
        raise ValueError('Не удалось определить границу защитной фразы')
    index = matches[-1]
    if index + 3 != len(words):
        raise ValueError('После защитной фразы обнаружена дополнительная речь')
    suffix_start = float(words[index]['start'])
    previous_end = float(words[index-1]['end'])
    if suffix_start < len(audio) / sample_rate * .45:
        raise ValueError('Некорректное положение защитной фразы')
    # Crop only verified quiet audio after the answer's word-end, leaving a
    # phonetic guard beyond the ASR estimate. Never crop at the word timestamp.
    start = max(0, previous_end + .06)
    end = suffix_start - .04
    step = max(1, round(sample_rate * .01))
    runs, run = [], []
    for i in range(round(start * sample_rate), round(end * sample_rate)-step+1, step):
        rms = float(np.sqrt(np.mean(audio[i:i+step]**2)))
        if rms < .001:
            run.append(i)
        else:
            if len(run) >= 5:
                runs.append(run)
            run = []
    if len(run) >= 5:
        runs.append(run)
    if not runs:
        raise ValueError('Нет безопасной тишины после ответа; защитная фраза не будет воспроизведена')
    run = runs[-1]
    cut = run[len(run)//2]
    result = np.concatenate([audio[:cut], np.zeros(round(sample_rate * .35), dtype=audio.dtype)])
    return result, cut / sample_rate
