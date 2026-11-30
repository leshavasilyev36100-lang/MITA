"""Fish -> Mita RVC at -2 semitones -> pitch-preserving 90% tempo."""
import json,time,shutil,subprocess
from service_rpc import BASE,Worker
from speech_text import remove_laughter

class FishVoice:
    def __init__(self):
        self.fish=Worker('fish_service.py',python=BASE/'venv_fish/Scripts/python.exe')
        self.rvc=Worker('qwen_rvc_service.py');self.last_timings={}
        self.config=json.loads((BASE/'fish_voice_config.json').read_text(encoding='utf-8'))
        self.ffmpeg=shutil.which('ffmpeg')
        if not self.ffmpeg:raise RuntimeError('Для темпа Fish не найден FFmpeg')

    def synthesize(self,text,name='reply'):
        import numpy as np,soundfile as sf
        if not name.replace('_','').isalnum():raise ValueError('Invalid sample name')
        folder=BASE/'output/fish';folder.mkdir(parents=True,exist_ok=True)
        raw=folder/(name+'_direct.wav');padded=folder/(name+'_padded.wav');converted=folder/(name+'_rvc.wav');output=folder/(name+'_mita.wav')
        if self.rvc.process is not None and self.rvc.process.poll() is None:self.rvc.call({'op':'park'})
        start=time.perf_counter()
        # First compilation can take several minutes on the Xeon.
        q=self.fish.call(dict(op='synthesize',text=remove_laughter(text) or 'Угу.',output=str(raw)),timeout=900)
        audio,sr=sf.read(raw,dtype='float32');sf.write(padded,np.pad(audio,(0,round(sr*.25))),sr)
        pitch=self.config.get('pitch_semitones',-2);tempo=self.config.get('tempo',.9)
        if isinstance(pitch,bool) or not isinstance(pitch,int) or not -12<=pitch<=12:raise ValueError('Invalid Fish pitch')
        if isinstance(tempo,bool) or not isinstance(tempo,(int,float)) or not .5<=tempo<=2:raise ValueError('Invalid Fish tempo')
        memory=self.fish.call({'op':'memory'})['result']
        parked=memory['free_bytes']<1024**3
        if parked:self.fish.call({'op':'park'})
        r=self.rvc.call(dict(op='rvc',audio=str(padded),output=str(converted),pitch=pitch))
        tempo_start=time.perf_counter();temporary=output.with_name(output.stem+'_part.wav')
        subprocess.run([self.ffmpeg,'-hide_banner','-loglevel','error','-y','-i',str(converted),'-af',f'atempo={tempo}',str(temporary)],check=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        temporary.replace(output)
        self.last_timings=dict(fish_worker_seconds=q['seconds'],fish_synthesis_seconds=q['result']['synthesis_seconds'],rvc_worker_seconds=r['seconds'],tempo_seconds=time.perf_counter()-tempo_start,total_seconds=time.perf_counter()-start,audio_seconds=sf.info(output).duration,parked_for_rvc=parked)
        return output

    def close(self):self.fish.close();self.rvc.close()
