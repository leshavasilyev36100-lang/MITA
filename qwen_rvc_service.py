"""Dedicated RVC worker: retain CUDA weights for standalone Qwen voice tests."""
from service_rpc import BASE,serve
from gpu_speech_worker import Speech

class QwenRVC(Speech):
    def __init__(self):
        super().__init__()
        self.torch.set_num_threads(1)
        from rvc_python.infer import RVCInference
        self.rvc=RVCInference(device=self.device)
        self.rvc.load_model(str(BASE/'models/Mita.pth'),index_path=str(BASE/'models/Mita.index'))
        self.rvc.set_params(f0method='rmvpe',f0up_key=0,protect=.33,index_rate=0.0)

    def park(self):
        # Dedicated process only. Parent closes it to release GPU memory.
        # Qwen and RVC together fit the tested standalone configuration.
        pass

    def __call__(self,request):
        if request.get('op')=='park':
            for module in self.rvc_modules():module.cpu()
            self.torch.cuda.empty_cache()
            return 'parked'
        if request.get('op')!='rvc':raise ValueError('Expected rvc')
        pitch=request.get('pitch',0)
        if isinstance(pitch,bool) or not isinstance(pitch,int) or not -12<=pitch<=12:raise ValueError('RVC pitch must be an integer from -12 to 12')
        # Reset on every request so a prior voice's shift never leaks into
        # another voice, Edge, or Qwen using the same worker implementation.
        self.rvc.set_params(f0up_key=pitch)
        import random,numpy as np
        random.seed(42);np.random.seed(42)
        self.torch.manual_seed(42);self.torch.cuda.manual_seed_all(42)
        return super().__call__(request)

if __name__=='__main__':serve(QwenRVC,'qwen_rvc_service.log')
