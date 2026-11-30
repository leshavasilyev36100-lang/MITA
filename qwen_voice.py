"""Standalone Qwen -> Mita RVC pipeline, preserving workers between replies."""
import json,time
from pathlib import Path
from service_rpc import BASE,Worker
from speech_text import remove_laughter

class QwenVoice:
    def __init__(self):
        runtime=BASE/'qwen_runtime.json'
        config=json.loads(runtime.read_text(encoding='utf-8')) if runtime.exists() else {}
        self.engine_name=config.get('engine','careful')
        from qwen_streaming import settings
        self.streaming_config=settings()
        self.stream_enabled=self.streaming_config['enabled'] and self.engine_name=='rewrite'
        if self.engine_name not in ('careful','rewrite'):raise ValueError('Unknown Qwen runtime engine')
        script='experimental/qwen_rewrite/service.py' if self.engine_name=='rewrite' else 'qwen_careful_service.py'
        if self.stream_enabled:script='experimental/qwen_streaming/service.py'
        self.qwen=Worker(script,python=BASE/'venv_qwen3/Scripts/python.exe')
        self.rvc=Worker('qwen_rvc_service.py')
        self.last_timings={}

    def _synthesize_qwen(self,request):
        try:return self.qwen.call(request)
        except Exception as error:
            if getattr(self,'engine_name','careful')!='rewrite':raise
            print('[Qwen TTS] Новый движок недоступен; использую сохранённый: '+str(error),flush=True)
            self.qwen.close();self.engine_name='careful';self.stream_enabled=False
            self.qwen=Worker('qwen_careful_service.py',python=BASE/'venv_qwen3/Scripts/python.exe')
            return self.qwen.call(request)

    @staticmethod
    def default_instruction():
        return 'Speak Russian with a mildly offended, quietly sulky tone. Speak softly and with restrained warmth, a little wounded pride and subtle reproach. Keep the voice composed, conversational and unhurried, with natural emphasis and clear, gently falling sentence endings.'

    def speak_stream(self,text,stop,on_start):
        from qwen_streaming import speak
        return speak(self,text,self.default_instruction(),stop,on_start,self.streaming_config)

    def synthesize(self,text,instruct=None,name='reply'):
        import numpy as np,soundfile as sf
        text=remove_laughter(text) or 'Угу.'
        instruction=instruct or self.default_instruction()
        folder=BASE/'output/qwen3_pipeline';folder.mkdir(parents=True,exist_ok=True)
        # Name is an identifier, never an arbitrary path supplied to the worker.
        if not name.replace('_','').isalnum():raise ValueError('Invalid sample name')
        raw=folder/(name+'_direct.wav');padded=folder/(name+'_padded.wav');final=folder/(name+'_mita.wav')
        start=time.perf_counter()
        if self.rvc.process is not None and self.rvc.process.poll() is None:
            self.rvc.call({'op':'park'})
        q=self._synthesize_qwen(dict(op='synthesize',text=text,instruct=instruction,output=str(raw)))
        from llm_runtime import keep_qwen_on_gpu
        parked_for_rvc=not keep_qwen_on_gpu()
        if not parked_for_rvc:
            memory=self.qwen.call({'op':'memory'})['result']
            parked_for_rvc=memory['free_bytes']<1024*1024*1024
        if parked_for_rvc:self.qwen.call({'op':'park'})
        a,sr=sf.read(raw,dtype='float32');sf.write(padded,np.pad(a,(0,round(sr*.25))),sr)
        r=self.rvc.call(dict(op='rvc',audio=str(padded),output=str(final)))
        total=time.perf_counter()-start
        self.last_timings=dict(qwen_worker_seconds=q['seconds'],qwen_synthesis_seconds=q['result']['synthesis_seconds'],rvc_worker_seconds=r['seconds'],total_seconds=total,audio_seconds=q['result']['audio_seconds'],parked_for_rvc=parked_for_rvc)
        return final

    def close(self):
        self.qwen.close();self.rvc.close()

def main():
    import argparse,numpy as np,soundfile as sf
    p=argparse.ArgumentParser();p.add_argument('--benchmark',action='store_true');p.add_argument('--text',default='Привет! Я рада тебя видеть. Как прошёл твой день?')
    args=p.parse_args()
    cases=json.loads((BASE/'qwen3_cases.json').read_text(encoding='utf-8'))[1:]
    if not args.benchmark:cases=[dict(name='custom',text=args.text,instruct=None)]
    rows=[];voice=QwenVoice()
    try:
        for i,case in enumerate([cases[0]]+cases):
            output=voice.synthesize(case['text'],case['instruct'],str(i)+'_'+case['name'])
            row=dict(name=case['name'],file=str(output),text=case['text'],**voice.last_timings)
            reference=BASE/'output/qwen3_tests'/(case['name']+'_direct.wav')
            if args.benchmark and reference.exists():
                a,sr=sf.read(reference);b,br=sf.read(output.with_name(output.stem.replace('_mita','_direct')+'.wav'))
                row['exact_original_qwen_pcm']=bool(sr==br and np.array_equal(a,b))
            rows.append(row)
            (output.parent/'pipeline_report.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(row,ensure_ascii=False),flush=True)
    finally:voice.close()

if __name__=='__main__':main()
