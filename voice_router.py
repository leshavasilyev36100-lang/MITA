"""Select installed voice engines without changing their reference profiles."""
import asyncio,time
from service_rpc import BASE,Worker
from asr_client import ASRWorker
from speech_text import remove_laughter
from launcher_core import ENGINES

class VoiceRouter:
    def __init__(self,backend):
        if backend not in ENGINES:raise ValueError('Неизвестная TTS: '+backend)
        self.backend=backend
        self.engine=None
        self.speech=ASRWorker()
        self.edge_rvc=None
        self.last_timings={}
        if backend=='f5':
            from mita_voice import MitaVoice
            self.engine=MitaVoice()
        elif backend=='qwen':
            from qwen_voice import QwenVoice
            self.engine=QwenVoice()
        elif backend=='silero':
            from silero_voice import SileroVoice
            self.engine=SileroVoice()
        else:self.edge_rvc=Worker('qwen_rvc_service.py')

    def transcribe(self,audio):
        if self.backend=='f5':return self.engine.transcribe(audio)
        if self.backend=='qwen':
            if self.engine.rvc.process is not None and self.engine.rvc.process.poll() is None:self.engine.rvc.call({'op':'park'})
            if self.engine.qwen.process is not None and self.engine.qwen.process.poll() is None:
                memory=self.engine.qwen.call({'op':'memory'})['result']
                if memory['free_bytes']<768*1024*1024:self.engine.qwen.call({'op':'park'})
        result=self.speech.call({'op':'transcribe','audio':str(audio)})
        print(f"[Whisper GPU] {result['seconds']:.2f} с",flush=True)
        return result['result']

    def prepare_for_llm(self):
        # Release voice weights before Ollama loads its 14B model. Workers and
        # their CPU copies survive; CUDA graphs are rebuilt on next synthesis.
        asr=getattr(self.engine,'asr',None) if self.backend=='f5' else getattr(self,'speech',None)
        if asr is not None:asr.prepare_for_llm()
        workers=[]
        if self.backend=='qwen':
            from llm_runtime import keep_qwen_on_gpu
            workers=[self.engine.rvc] if keep_qwen_on_gpu() else [self.engine.qwen,self.engine.rvc]
        elif self.backend=='silero':workers=[self.engine.silero,self.engine.rvc]
        elif self.edge_rvc is not None:workers=[self.edge_rvc]
        for worker in workers:
            if worker.process is not None and worker.process.poll() is None:
                worker.call({'op':'park'})

    @property
    def stream_enabled(self):
        return self.backend=='qwen' and getattr(self.engine,'stream_enabled',False)

    def speak_stream(self,text,stop,on_start):
        try:return self.engine.speak_stream(text,stop,on_start)
        finally:self.last_timings=dict(self.engine.last_timings)

    def synthesize(self,text,emotion='neutral'):
        text=remove_laughter(text) or 'Угу.'
        if self.engine is not None:
            result=self.engine.synthesize(text,emotion) if self.backend=='f5' else self.engine.synthesize(text)
            self.last_timings=dict(self.engine.last_timings)
            print('[Голос GPU]',self.last_timings,flush=True)
            return result
        import sys
        vendor=str(BASE/'vendor_edge')
        if vendor not in sys.path:sys.path.insert(0,vendor)
        import edge_tts,numpy as np,soundfile as sf
        folder=BASE/'temp';folder.mkdir(exist_ok=True)
        raw=folder/'edge_raw.mp3';padded=folder/'edge_padded.wav';final=BASE/'output/mita_edge.wav'
        start=time.monotonic()
        from edge_synthesis import save_edge_audio
        asyncio.run(save_edge_audio(text,raw))
        edge_seconds=time.monotonic()-start
        # libsndfile handles MP3 in the installed environment; no FFmpeg shell.
        a,sr=sf.read(raw,dtype='float32')
        if a.ndim>1:a=a.mean(axis=1)
        sf.write(padded,np.pad(a,(0,round(sr*.25))),sr)
        result=self.edge_rvc.call({'op':'rvc','audio':str(padded),'output':str(final)})
        self.last_timings=dict(edge=edge_seconds,rvc=result['seconds'],total=time.monotonic()-start)
        print('[Голос GPU]',self.last_timings,flush=True)
        return final

    def close(self):
        self.speech.close()
        if self.engine is not None:self.engine.close()
        if self.edge_rvc is not None:self.edge_rvc.close()
