"""Persistent conservative Qwen worker; no alternate sampler or fast decoder."""
from service_rpc import BASE,serve
import os
os.environ.setdefault('HF_HUB_OFFLINE','1')
os.environ.setdefault('TOKENIZERS_PARALLELISM','false')

class QwenSpeech:
    def __init__(self):
        import torch
        from qwen_tts import Qwen3TTSModel
        from qwen_careful_backend import PredictorGraphs
        torch.set_num_threads(1)
        self.torch=torch
        self.model=Qwen3TTSModel.from_pretrained(str(BASE/'models/qwen3_customvoice'),device_map='cuda:0',dtype=torch.bfloat16,attn_implementation='sdpa')
        self.graphs=PredictorGraphs(self.model)

    def __call__(self,request):
        import numpy as np,soundfile as sf,time
        from transformers import set_seed
        from pathlib import Path
        if request.get('op')=='memory':
            # Release unused allocations, retaining live weights and CUDA graphs.
            self.torch.cuda.empty_cache()
            free,total=self.torch.cuda.mem_get_info()
            return dict(free_bytes=free,total_bytes=total)
        if request.get('op')=='park':
            if self.graphs is not None:
                self.graphs.close()
                self.graphs=None
                self.model.model.to('cpu')
                tokenizer=self.model.model.speech_tokenizer
                tokenizer.model.to('cpu')
                tokenizer.device=self.torch.device('cpu')
                self.model.device=self.torch.device('cpu')
                self.torch.cuda.empty_cache()
            return 'parked'
        if request.get('op')!='synthesize':raise ValueError('Expected synthesize')
        if self.graphs is None:
            from qwen_careful_backend import PredictorGraphs
            self.model.model.to('cuda:0')
            tokenizer=self.model.model.speech_tokenizer
            tokenizer.model.to('cuda:0')
            tokenizer.device=self.torch.device('cuda:0')
            self.model.device=self.torch.device('cuda:0')
            self.graphs=PredictorGraphs(self.model)
        set_seed(42)
        start=time.perf_counter()
        with self.torch.inference_mode():
            waves,sr=self.model.generate_custom_voice(text=request['text'],language='Russian',speaker='Serena',instruct=request['instruct'],max_new_tokens=1024)
        self.torch.cuda.synchronize()
        elapsed=time.perf_counter()-start
        audio=np.asarray(waves[0],dtype='float32')
        if not len(audio) or not np.isfinite(audio).all():raise RuntimeError('Invalid Qwen audio')
        output=Path(request['output']);output.parent.mkdir(parents=True,exist_ok=True)
        sf.write(output,audio,sr)
        return dict(file=str(output),synthesis_seconds=elapsed,audio_seconds=len(audio)/sr,graph_count=len(self.graphs.graphs))

if __name__=='__main__':serve(QwenSpeech,'qwen_careful_service.log')
