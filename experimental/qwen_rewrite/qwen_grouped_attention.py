# Derived from Qwen3-TTS modeling_qwen3_tts.py.
# Copyright 2026 The Qwen team, Alibaba Group and the HuggingFace Inc. team.
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy at http://www.apache.org/licenses/LICENSE-2.0
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# Modified for MITA: grouped deterministic capture; dynamic cache unchanged.
"""Original Q/K/V projection and rotary operations in one deterministic graph.

Dynamic KV cache and SDPA are deliberately unchanged: no padding/bucketing,
different attention kernels, precision changes, or random sampling in capture.
"""
import torch
from qwen_tts.core.models.modeling_qwen3_tts import (
    apply_multimodal_rotary_pos_emb,ALL_ATTENTION_FUNCTIONS,eager_attention_forward)

class GroupedAttentionGraphs:
    def __init__(self,model):
        self.entries=[]
        baseline=model.model.talker.code_predictor._mita_predictor_graphs
        norm_original={id(module):original for _,module,original,_ in baseline.talker_graphs.entries}
        self.norms=[]
        for layer in model.model.talker.model.layers:
            attention=layer.self_attn
            for norm in (attention.q_norm,attention.k_norm):
                self.norms.append((norm,norm.forward))
                norm.forward=norm_original[id(norm)]
            original=attention.forward;states={}
            attention.forward=self.wrap(attention,original,states)
            self.entries.append((attention,original,states))

    @staticmethod
    def wrap(attention,original,states):
        def forward(hidden_states,position_embeddings,attention_mask,past_key_values=None,cache_position=None,**kwargs):
            if torch.is_grad_enabled() or hidden_states.shape[:2]!=(1,1) or hidden_states.device.type!='cuda':
                return original(hidden_states,position_embeddings,attention_mask,past_key_values=past_key_values,cache_position=cache_position,**kwargs)
            if past_key_values is not None and past_key_values.get_seq_length(attention.layer_idx)==0:
                return original(hidden_states,position_embeddings,attention_mask,past_key_values=past_key_values,cache_position=cache_position,**kwargs)
            cos,sin=position_embeddings
            key=(hidden_states.shape,hidden_states.dtype,cos.shape,sin.shape,hidden_states.device)
            if key not in states:
                h=hidden_states.clone();c=cos.clone();s=sin.clone()
                def project():
                    shape=(*h.shape[:-1],-1,attention.head_dim)
                    q=attention.q_norm(attention.q_proj(h).view(shape)).transpose(1,2)
                    k=attention.k_norm(attention.k_proj(h).view(shape)).transpose(1,2)
                    v=attention.v_proj(h).view(shape).transpose(1,2)
                    q,k=apply_multimodal_rotary_pos_emb(q,k,c,s,attention.rope_scaling['mrope_section'],attention.rope_scaling['interleaved'])
                    return q,k,v
                stream=torch.cuda.Stream(device=h.device);stream.wait_stream(torch.cuda.current_stream())
                with torch.cuda.stream(stream):
                    for _ in range(3):project()
                torch.cuda.current_stream().wait_stream(stream)
                graph=torch.cuda.CUDAGraph()
                with torch.cuda.graph(graph,stream=stream):output=project()
                states[key]=(h,c,s,graph,output)
            h,c,s,graph,output=states[key]
            h.copy_(hidden_states);c.copy_(cos);s.copy_(sin);graph.replay()
            q,k,v=output
            if past_key_values is not None:
                k,v=past_key_values.update(k,v,attention.layer_idx,{'sin':sin,'cos':cos,'cache_position':cache_position})
            interface=eager_attention_forward if attention.config._attn_implementation=='eager' else ALL_ATTENTION_FUNCTIONS[attention.config._attn_implementation]
            result,weights=interface(attention,q,k,v,attention_mask,dropout=0.,scaling=attention.scaling,sliding_window=attention.sliding_window,**kwargs)
            result=result.reshape(*hidden_states.shape[:-1],-1).contiguous()
            return attention.o_proj(result),weights
        return forward

    def close(self):
        torch.cuda.synchronize()
        for attention,original,states in self.entries:
            attention.forward=original;states.clear()
        for norm,forward in self.norms:norm.forward=forward
