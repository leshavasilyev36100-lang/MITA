"""Optional CUDA-graph adapter for pinned qwen-tts 0.1.1.

Does not modify installed packages or the original HF decoding path on disk.
The vendored decoder and its license/source hashes live in qwen_fast/.
"""
import inspect
import textwrap
import types
from importlib.metadata import version
from qwen_fast.fast_generation import Qwen3TTSFastGenerator, SamplingConfig

def enable_fast(model):
    if version('qwen-tts') != '0.1.1':
        raise RuntimeError('Fast adapter requires tested qwen-tts==0.1.1')
    if getattr(model.model, '_mita_fast', None) is not None:
        return model.model._mita_fast
    fast = Qwen3TTSFastGenerator(model.model, use_cuda_graph=True, fuse_layers=True)
    original = model.model.generate
    source = textwrap.dedent(inspect.getsource(original))
    marker = '    # forward\n    talker_result = self.talker.generate('
    if source.count(marker) != 1:
        raise RuntimeError('Unsupported Qwen generate implementation; no patch applied')
    insertion = '''return fast.generate(
    inputs_embeds=talker_input_embeds, attention_mask=talker_attention_mask,
    trailing_text_hidden=trailing_text_hiddens, tts_pad_embed=tts_pad_embed,
    max_new_tokens=max_new_tokens, min_new_tokens=talker_kwargs['min_new_tokens'],
    eos_token_id=talker_kwargs['eos_token_id'], suppress_tokens=talker_kwargs['suppress_tokens'],
    talker_sampling=SamplingConfig.create(do_sample,top_k,top_p,temperature,repetition_penalty,self.config.talker_config.vocab_size),
    subtalker_sampling=SamplingConfig.create(subtalker_dosample,subtalker_top_k,subtalker_top_p,subtalker_temperature,vocab_size=self.config.talker_config.code_predictor_config.vocab_size))
'''
    # Compile the installed method with its original global namespace. Only
    # substitute decoding; all text/language/instruction preparation stays intact.
    source = source.replace(marker, textwrap.indent(insertion, '    ') + marker, 1)
    namespace = dict(inspect.unwrap(original).__globals__)
    namespace.update(fast=fast, SamplingConfig=SamplingConfig)
    exec(compile(source, '<mita-qwen-fast-adapter>', 'exec'), namespace)
    model.model.generate = types.MethodType(namespace['generate'], model.model)
    model.model._mita_fast = fast
    return fast
