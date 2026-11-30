# Based on the decoding interface of Hugging Face Transformers.
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy at http://www.apache.org/licenses/LICENSE-2.0
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# Modified for MITA: own single-batch loop and reusable predictor setup.
"""Isolated single-utterance decoder for the pinned MITA Qwen runtime.

Own decoding loop and cached predictor setup. Original weights, forwards,
logits processors, softmax and torch.multinomial are retained deliberately.
"""
import types
import torch
from transformers import DynamicCache
from transformers.generation.utils import GenerateDecoderOnlyOutput

class QwenDecoderEngine:
    def __init__(self, model):
        self.talker=model.model.talker
        self.predictor=self.talker.code_predictor
        self.original_samples={}
        self.original_predictor_generate=self.predictor.generate
        self.original_talker_generate=self.talker.generate
        self.samplers={}
        self.template=None
        self.counters=dict(main_steps=0,predictor_steps=0,cached_predictor_calls=0)
        owner=self
        for module in (self.talker,self.predictor):
            self.original_samples[module]=module._sample
            def sample(module,input_ids,logits_processor,stopping_criteria,generation_config,synced_gpus=False,streamer=None,**model_kwargs):
                if (input_ids.shape[0]!=1 or synced_gpus or streamer is not None
                    or generation_config.is_assistant
                    or generation_config.max_time is not None or generation_config.stop_strings
                    or (module is owner.predictor and generation_config.eos_token_id is not None)
                    or generation_config.output_scores or generation_config.output_logits
                    or generation_config.output_attentions):
                    return owner.original_samples[module](input_ids,logits_processor,stopping_criteria,generation_config,synced_gpus=synced_gpus,streamer=streamer,**model_kwargs)
                if module is owner.predictor:
                    owner.template=(logits_processor,stopping_criteria,generation_config,
                        {key:value for key,value in model_kwargs.items() if key not in ('inputs_embeds','past_key_values','cache_position')})
                return owner.decode(module,input_ids,logits_processor,stopping_criteria,generation_config,model_kwargs)
            module._sample=types.MethodType(sample,module)
            self.samplers[module]=sample

        def talker_generate(module,*args,**kwargs):
            # Transformers 4.57 resolves _sample on type(self), not the instance.
            # Its callable custom_generate hook is the supported local override.
            return owner.original_talker_generate(*args,custom_generate=owner.samplers[module],**kwargs)
        self.talker.generate=types.MethodType(talker_generate,self.talker)

        def predictor_generate(module,*args,**kwargs):
            expected={'inputs_embeds','max_new_tokens','do_sample','top_p','top_k','temperature','output_hidden_states','return_dict_in_generate'}
            matches=(not args and set(kwargs)==expected and kwargs['max_new_tokens']==15
                and kwargs['do_sample'] is True and kwargs['top_p']==1.0
                and kwargs['top_k']==50 and kwargs['temperature']==.9
                and kwargs['output_hidden_states'] is True and kwargs['return_dict_in_generate'] is True
                and kwargs['inputs_embeds'].shape[:2]==(1,2))
            template_matches=False
            if owner.template is not None:
                processors,criteria,config,initial=owner.template
                template_matches=(config.do_sample and config.top_k==50 and config.top_p==1.0
                    and config.temperature==.9 and config.max_length==15
                    and config.eos_token_id is None
                    and tuple(type(item).__name__ for item in processors)==('TemperatureLogitsWarper','TopKLogitsWarper'))
            if not matches or not template_matches:
                return owner.original_predictor_generate(*args,custom_generate=owner.samplers[module],**kwargs)
            processors,criteria,config,initial=owner.template
            embeds=kwargs['inputs_embeds']
            prepared=dict(initial,inputs_embeds=embeds,
                past_key_values=DynamicCache(config=module.config))
            ids=torch.empty((1,0),dtype=torch.long,device=embeds.device)
            owner.counters['cached_predictor_calls']+=1
            return owner.decode(module,ids,processors,criteria,config,prepared)
        self.predictor.generate=types.MethodType(predictor_generate,self.predictor)

    def decode(self,module,ids,processors,criteria,config,kwargs):
        remaining=config.max_length-ids.shape[-1]
        if remaining<1:raise ValueError('No decoding budget')
        kwargs=module._get_initial_cache_position(ids.shape[-1],ids.device,kwargs)
        hidden=[] if config.output_hidden_states else None
        is_predictor=module is self.predictor
        for step in range(remaining):
            inputs=module.prepare_inputs_for_generation(ids,**kwargs)
            output=module(**inputs,return_dict=True)
            kwargs=module._update_model_kwargs_for_generation(output,kwargs,is_encoder_decoder=False)
            logits=output.logits[:,-1,:].to(copy=True,dtype=torch.float32,device=ids.device)
            scores=processors(ids,logits)
            if hidden is not None:hidden.append(output.hidden_states)
            if config.do_sample:
                probs=torch.nn.functional.softmax(scores,dim=-1)
                token=torch.multinomial(probs,num_samples=1).squeeze(1)
            else:token=torch.argmax(scores,dim=-1)
            ids=torch.cat([ids,token[:,None]],dim=-1)
            self.counters['predictor_steps' if is_predictor else 'main_steps']+=1
            # The internal codec predictor has no EOS and always emits 15 codes.
            if not is_predictor and bool(criteria(ids,None).all()):break
            del output
        if config.return_dict_in_generate:
            return GenerateDecoderOnlyOutput(sequences=ids,hidden_states=tuple(hidden) if hidden is not None else None,past_key_values=kwargs.get('past_key_values'))
        return ids

    def close(self):
        self.talker.generate=self.original_talker_generate
        self.predictor.generate=self.original_predictor_generate
        for module,method in self.original_samples.items():module._sample=method
        self.template=None
