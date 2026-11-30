"""Experimental single-request audio streaming; production Qwen service unchanged."""
import sys,pathlib,importlib.util,json,time,os
HERE=pathlib.Path(__file__).resolve().parent;BASE=pathlib.Path(__file__).resolve().parents[2]
sys.path[:0]=[str(BASE),str(BASE/'experimental/qwen_rewrite')]
from service_rpc import serve
spec=importlib.util.spec_from_file_location('production_rewrite',BASE/'experimental/qwen_rewrite/service.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class StreamingSpeech(module.RewriteSpeech):
    def __call__(self,request):
        if request.get('op')!='stream':return super().__call__(request)
        import numpy as np,soundfile as sf
        self.activate()
        folder=pathlib.Path(request['directory']);folder.mkdir(parents=True,exist_ok=True)
        manifest=folder/'events.jsonl';events=manifest.open('w',encoding='utf-8',buffering=1)
        started=time.perf_counter();codes=[];committed=0;next_frame=24;rows=[]
        decoder=self.model.model.speech_tokenizer
        def emit(wave,rate,final=False):
            nonlocal committed
            safe=len(wave) if final else max(0,len(wave)-round(rate*request.get('lookahead_seconds',.64)))
            if safe<=committed:return
            piece=wave[committed:safe];path=folder/f'chunk_{len(rows):03d}.wav'
            temporary=path.with_suffix('.tmp.wav');sf.write(temporary,piece,rate);os.replace(temporary,path)
            row=dict(index=len(rows),file=str(path),sample_rate=rate,start=committed,end=safe,seconds=len(piece)/rate,ready=time.perf_counter()-started,final=final)
            rows.append(row);events.write(json.dumps(row)+'\n');events.flush();committed=safe
        def hook(model,args,output):
            nonlocal next_frame
            if (folder/'cancel').exists():raise RuntimeError('Stream cancelled')
            group=output.hidden_states[-1]
            if group is None or not self.torch.is_tensor(group):return
            if group.ndim!=2 or group.shape[-1]!=16:raise ValueError(f'Unexpected codec shape {group.shape}')
            if int(group[0,0])==2150:return
            codes.append(group[0].detach().clone())
            if len(codes)>=next_frame:
                wave,rate=decoder.decode([dict(audio_codes=self.torch.stack(codes))])
                emit(wave[0],rate);next_frame+=24
        handle=self.model.model.talker.register_forward_hook(hook)
        try:
            result=super().__call__(dict(request,op='synthesize',output=str(folder/'full.wav')))
            handle.remove()
            wave,rate=sf.read(folder/'full.wav',dtype='float32');emit(wave,rate,True)
            joined=np.concatenate([sf.read(row['file'],dtype='float32')[0] for row in rows]);sf.write(folder/'stream_joined.wav',joined,rate)
            self.torch.save(self.torch.stack(codes).cpu(),folder/'codes.pt')
            error=joined-wave[:len(joined)]
            result.update(stream_seconds=time.perf_counter()-started,first_chunk_seconds=rows[0]['ready'],chunks=len(rows),prefix_error_rms=float(np.sqrt(np.mean(error**2))),prefix_error_peak=float(np.max(abs(error))),manifest=str(manifest))
            return result
        finally:handle.remove();events.close()
if __name__=='__main__':serve(StreamingSpeech,'qwen_streaming_trial.log')
