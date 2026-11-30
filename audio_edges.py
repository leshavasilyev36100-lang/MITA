"""Trim only quiet outer margins; never remove pauses inside a spoken chunk."""
import numpy as np

def trim_outer_silence(audio, sample_rate, guard_seconds=.06):
    window = max(1, round(sample_rate * .01))
    rms = np.array([np.sqrt(np.mean(audio[i:i + window] ** 2))
                    for i in range(0, len(audio), window)])
    if not len(rms):
        return audio
    threshold = max(1e-5, min(.001, float(rms.max()) * .01))
    active = np.flatnonzero(rms > threshold)
    if not len(active):
        return audio
    guard = round(sample_rate * guard_seconds)
    start = max(0, int(active[0]) * window - guard)
    end = min(len(audio), (int(active[-1]) + 1) * window + guard)
    return audio[start:end]
