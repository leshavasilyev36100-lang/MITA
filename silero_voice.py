"""Local Silero -> existing Mita RVC; preserve both workers between turns."""
import time,json
from service_rpc import BASE,Worker
from speech_text import remove_laughter

class SileroVoice:
    def __init__(self):
        self.silero=Worker('silero_service.py');self.rvc=Worker('qwen_rvc_service.py');self.last_timings={}
        self.pitches=json.loads((BASE/'silero_profiles.json').read_text(encoding='utf-8'))['pitch_semitones']
    def synthesize(self,text,speaker='xenia',name='reply'):
        import numpy as np,soundfile as sf
        if not name.replace('_','').isalnum():raise ValueError('Invalid sample name')
        folder=BASE/'output/silero';folder.mkdir(parents=True,exist_ok=True)
        raw=folder/(name+'_direct.wav');padded=folder/(name+'_padded.wav');final=folder/(name+'_mita.wav')
        start=time.perf_counter()
        q=self.silero.call(dict(op='synthesize',text=remove_laughter(text) or 'Угу.',speaker=speaker,output=str(raw)))
        a,sr=sf.read(raw,dtype='float32');sf.write(padded,np.pad(a,(0,round(sr*.25))),sr)
        r=self.rvc.call(dict(op='rvc',audio=str(padded),output=str(final),pitch=self.pitches.get(speaker,0)))
        self.last_timings=dict(silero_worker_seconds=q['seconds'],silero_synthesis_seconds=q['result']['synthesis_seconds'],rvc_worker_seconds=r['seconds'],total_seconds=time.perf_counter()-start,audio_seconds=q['result']['audio_seconds'])
        return final
    def close(self):self.silero.close();self.rvc.close()
