"""Independent rewritten Qwen decoder; original service remains a fallback."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from service_rpc import serve
from qwen_careful_service import QwenSpeech

class RewriteSpeech(QwenSpeech):
    def __init__(self):
        super().__init__()
        self.rewrite=None;self.grouped=None
        self.activate()

    def activate(self):
        if self.graphs is None:
            from qwen_careful_backend import PredictorGraphs
            self.model.model.to('cuda:0')
            tokenizer=self.model.model.speech_tokenizer
            tokenizer.model.to('cuda:0');tokenizer.device=self.torch.device('cuda:0')
            self.model.device=self.torch.device('cuda:0')
            self.graphs=PredictorGraphs(self.model)
        if self.rewrite is None:
            # Model imports print diagnostics; load only after RPC redirects logs.
            from qwen_rewrite_engine import QwenDecoderEngine
            from qwen_grouped_attention import GroupedAttentionGraphs
            self.rewrite=QwenDecoderEngine(self.model)
            self.grouped=GroupedAttentionGraphs(self.model)

    def close_rewrite(self):
        if self.grouped is not None:self.grouped.close();self.grouped=None
        if self.rewrite is not None:self.rewrite.close();self.rewrite=None

    def __call__(self,request):
        if request.get('op')=='park':self.close_rewrite()
        if request.get('op')=='synthesize':self.activate()
        result=super().__call__(request)
        if request.get('op')=='synthesize':
            result['engine']='rewrite'
            result['decoder_counters']=dict(self.rewrite.counters)
        return result

if __name__=='__main__':serve(RewriteSpeech,'qwen_rewrite_service.log')
