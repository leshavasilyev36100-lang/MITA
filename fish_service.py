"""Persistent compiled Fish Speech 1.5, one full utterance per request."""
import os,sys,time,json
from pathlib import Path
from service_rpc import BASE,serve
for key,value in dict(HF_HOME=str(BASE/'models/hf_cache'),HF_HUB_OFFLINE='1',TORCHINDUCTOR_CACHE_DIR=str(BASE/'temp/fish_inductor'),TRITON_CACHE_DIR=str(BASE/'temp/fish_triton'),TOKENIZERS_PARALLELISM='false',TQDM_DISABLE='1',TORCHINDUCTOR_COMPILE_THREADS='1').items():os.environ[key]=value
sys.path.insert(0,str(BASE/'fish_speech_15'))

class FishSpeech:
    def __init__(self):
        import torch,numpy as np,soundfile as sf,torchaudio
        from tools.llama.generate import load_model,generate_long
        from tools.vqgan.inference import load_model as load_decoder
        self.torch=torch;self.np=np;self.sf=sf;self.generate_long=generate_long
        torch.set_num_threads(1)
        self.config=json.loads((BASE/'fish_voice_config.json').read_text(encoding='utf-8'))
        self.decoder=load_decoder('firefly_gan_vq',BASE/'models/fish_speech_15/firefly-gan-vq-fsq-8x1024-21hz-generator.pth','cuda')
        profile=json.loads((BASE/'voice_config.json').read_text(encoding='utf-8'))['references']['neutral']
        audio,sr=sf.read(BASE/profile['audio'],dtype='float32')
        if audio.ndim>1:audio=audio.mean(axis=1)
        wave=torchaudio.functional.resample(torch.from_numpy(audio).unsqueeze(0),sr,self.decoder.spec_transform.sample_rate).unsqueeze(0).cuda()
        with torch.inference_mode():self.prompt=self.decoder.encode(wave,torch.tensor([wave.shape[-1]],device='cuda'))[0][0]
        self.reference_text=profile['text']
        self.model,self.original_decode=load_model(BASE/'models/fish_speech_15','cuda',torch.bfloat16,compile=False)
        self.cache_tokens=self.config.get('cache_tokens',8192)
        if self.cache_tokens not in (2048,4096,8192):raise ValueError('Invalid Fish cache size')
        self.model.config.max_seq_len=self.cache_tokens
        with torch.device('cuda'):self.model.setup_caches(max_batch_size=1,max_seq_len=self.cache_tokens,dtype=next(self.model.parameters()).dtype)
        self.compiled_decode=torch.compile(self.original_decode,fullgraph=True,backend='inductor',options={'triton.cudagraphs':False})
        self.graph=None;self.parked=False

    def activate(self):
        if self.parked:
            self.model.to('cuda');self.decoder.to('cuda');self.prompt=self.prompt.cuda();self.parked=False
        if self.config.get('manual_graph',False) and self.graph is None:
            from fish_decode_graph import ManualDecodeGraph
            self.graph=ManualDecodeGraph(self.compiled_decode)

    def park(self):
        if self.graph is not None:self.graph.close();self.graph=None
        if not self.parked:
            self.model.cpu();self.decoder.cpu();self.prompt=self.prompt.cpu();self.parked=True
            self.torch.cuda.empty_cache()

    def __call__(self,request):
        if request.get('op')=='park':self.park();return 'parked'
        if request.get('op')=='memory':
            self.torch.cuda.empty_cache();free,total=self.torch.cuda.mem_get_info()
            return dict(free_bytes=free,total_bytes=total)
        if request.get('op')!='synthesize':raise ValueError('Expected synthesize')
        self.activate();torch=self.torch
        torch.manual_seed(42);torch.cuda.manual_seed(42);torch.cuda.synchronize();start=time.perf_counter()
        codes=[]
        with torch.inference_mode():
            for response in self.generate_long(model=self.model,device='cuda',decode_one_token=self.graph or self.compiled_decode,text=request['text'],num_samples=1,max_new_tokens=1800,top_p=.7,repetition_penalty=1.2,temperature=.7,compile=True,iterative_prompt=False,prompt_text=self.reference_text,prompt_tokens=self.prompt):
                if response.action=='sample':codes.append(response.codes)
            if not codes:raise RuntimeError('Fish returned no speech codes')
            all_codes=torch.cat(codes,dim=1)
            decoded,_=self.decoder.decode(indices=all_codes[None],feature_lengths=torch.tensor([all_codes.shape[1]],device='cuda'))
            torch.cuda.synchronize()
        elapsed=time.perf_counter()-start
        audio=decoded[0,0].float().cpu().numpy()
        if not len(audio) or not self.np.isfinite(audio).all():raise RuntimeError('Invalid Fish audio')
        output=Path(request['output']);output.parent.mkdir(parents=True,exist_ok=True)
        sr=self.decoder.spec_transform.sample_rate;self.sf.write(output,audio,sr)
        return dict(file=str(output),synthesis_seconds=elapsed,audio_seconds=len(audio)/sr,cache_tokens=self.cache_tokens,manual_graph=self.graph is not None)

if __name__=='__main__':serve(FishSpeech,'fish_service.log')
