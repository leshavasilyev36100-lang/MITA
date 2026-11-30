"""Capture original stateless talker norm/MLP operations; no decoding changes."""
import torch

class StatelessTalkerGraphs:
    def __init__(self, model):
        self.entries=[]
        for name,module in model.model.talker.model.named_modules():
            if module.__class__.__name__ not in ('Qwen3TTSRMSNorm','Qwen3TTSMLP','Qwen3TTSTalkerMLP','Qwen3TTSTalkerTextMLP'):
                continue
            original=module.forward
            states={}
            def forward(x, _original=original, _states=states):
                if torch.is_grad_enabled() or x.device.type!='cuda' or x.ndim not in (3,4) or x.shape[:2]!=(1,1):
                    return _original(x)
                key=(tuple(x.shape),x.dtype,x.device)
                if key not in _states:
                    static=x.clone()
                    stream=torch.cuda.Stream(device=x.device)
                    stream.wait_stream(torch.cuda.current_stream())
                    with torch.cuda.stream(stream):
                        for _ in range(3):_original(static)
                    torch.cuda.current_stream().wait_stream(stream)
                    graph=torch.cuda.CUDAGraph()
                    with torch.cuda.graph(graph,stream=stream):output=_original(static)
                    _states[key]=(static,graph,output)
                static,graph,output=_states[key]
                static.copy_(x);graph.replay()
                # HF retains hidden-state references; each step needs its own tensor.
                return output.clone()
            module.forward=forward
            self.entries.append((name,module,original,states))

    def close(self):
        torch.cuda.synchronize()
        for _,module,original,states in self.entries:
            module.forward=original;states.clear()
