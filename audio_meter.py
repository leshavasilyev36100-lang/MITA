"""Shared peak statistic and a logarithmic *display*; thresholds remain PCM peaks."""
import math
MAX_PEAK=32767
def sample_peak(data):
    return int(abs(data.astype('int32')).max()) if data.size else 0
def peak_position(peak):
    peak=max(0,min(MAX_PEAK,float(peak)))
    if peak<=0:return 0.
    return max(0.,min(1.,(20*math.log10(peak/MAX_PEAK)+60)/60))
def position_peak(position):
    position=max(0.,min(1.,float(position)))
    if position<=0:return 1
    return max(1,min(MAX_PEAK,round(MAX_PEAK*10**((position*60-60)/20))))
