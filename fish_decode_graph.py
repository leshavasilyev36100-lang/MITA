"""Experimental capture of the compiled original Fish decoding step."""
import torch

class ManualDecodeGraph:
    def __init__(self, decode):
        self.decode=decode
        self.states={}

    def __call__(self, **kwargs):
        key=tuple((name,tuple(value.shape),value.dtype,value.device)
                  for name,value in kwargs.items() if isinstance(value,torch.Tensor))
        if key not in self.states:
            static={name:value.clone() if isinstance(value,torch.Tensor) else value for name,value in kwargs.items()}
            # Compile and initialize workspaces before capture, never inside it.
            stream=torch.cuda.Stream()
            stream.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(stream):
                for _ in range(3):self.decode(**static)
            torch.cuda.current_stream().wait_stream(stream)
            graph=torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph,stream=stream):
                output=self.decode(**static)
            self.states[key]=(static,graph,output)
        static,graph,output=self.states[key]
        for name,value in kwargs.items():
            if isinstance(value,torch.Tensor):static[name].copy_(value)
        graph.replay()
        # Each generation step retains its codebook; do not return aliased storage.
        return output.clone()

    def close(self):
        torch.cuda.synchronize()
        self.states.clear()
