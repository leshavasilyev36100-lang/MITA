"""Capture only original Qwen predictor forward; never replace generation/sampling.

Tested with qwen-tts 0.1.1, transformers 4.57.3, torch 2.10.0+cu128.
Call close() before moving/replacing model weights or changing precision.
"""
from importlib.metadata import version
import torch
from transformers import DynamicCache

class PredictorGraphs:
    def __init__(self, model):
        if version('qwen-tts')!='0.1.1' or version('transformers')!='4.57.3':
            raise RuntimeError('Unsupported Qwen/transformers version')
        self.predictor=model.model.talker.code_predictor
        if self.predictor.training:
            raise RuntimeError('Only evaluation mode is supported')
        if getattr(self.predictor,'_mita_predictor_graphs',None) is not None:
            raise RuntimeError('Predictor already accelerated')
        self.original=self.predictor.forward
        self.graphs={}
        self.predictor.forward=self.forward
        self.predictor._mita_predictor_graphs=self
        from qwen_fixed_steps import FixedPredictorSteps
        from qwen_stateless_graphs import StatelessTalkerGraphs
        self.fixed_steps=FixedPredictorSteps(model)
        self.talker_graphs=StatelessTalkerGraphs(model)

    @staticmethod
    def _copy_cache(cache):
        if cache is None:return None
        return DynamicCache.from_legacy_cache(tuple((layer.keys.clone(),layer.values.clone())
            for layer in cache.layers if layer.is_initialized))

    def forward(self,*args,**kwargs):
        # The accelerated path is intentionally narrow: normal single-utterance
        # CUDA inference only, with the original HF generation arguments.
        if args or torch.is_grad_enabled():return self.original(*args,**kwargs)
        tensors=[v for v in kwargs.values() if isinstance(v,torch.Tensor)]
        if not tensors or any(v.device.type!='cuda' for v in tensors):
            return self.original(**kwargs)
        cache=kwargs.get('past_key_values')
        key=(tuple((k,tuple(v.shape),str(v.dtype),str(v.device)) for k,v in kwargs.items() if isinstance(v,torch.Tensor)),
            tuple((k,v) for k,v in kwargs.items() if isinstance(v,(int,float,str,bool,type(None)))),
            cache.get_seq_length() if cache is not None else 0)
        if key not in self.graphs:
            if len(self.graphs)>=32:raise RuntimeError('Unexpected predictor graph count')
            static={k:v.clone() if isinstance(v,torch.Tensor) else v for k,v in kwargs.items()}
            static['past_key_values']=self._copy_cache(cache)
            input_cache=static['past_key_values']
            def call():
                params=dict(static)
                if input_cache is not None:
                    # Fresh Python cache wrapper per trace invocation; the
                    # immutable input KV tensors retain their GPU addresses.
                    params['past_key_values']=DynamicCache.from_legacy_cache(tuple(
                        (layer.keys,layer.values) for layer in input_cache.layers if layer.is_initialized))
                return self.original(**params)
            stream=torch.cuda.Stream(device=tensors[0].device)
            stream.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(stream):
                for _ in range(3):call()
            torch.cuda.current_stream().wait_stream(stream)
            graph=torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph,stream=stream):output=call()
            self.graphs[key]=(static,graph,output)
        static,graph,output=self.graphs[key]
        for k,v in kwargs.items():
            if isinstance(v,torch.Tensor):static[k].copy_(v)
        if cache is not None:
            for dst,src in zip(static['past_key_values'].layers,cache.layers):
                if src.is_initialized:
                    dst.keys.copy_(src.keys)
                    dst.values.copy_(src.values)
        graph.replay()
        return output

    def close(self):
        torch.cuda.synchronize()
        self.fixed_steps.close()
        self.talker_graphs.close()
        self.predictor.forward=self.original
        self.predictor._mita_predictor_graphs=None
        self.graphs.clear()
