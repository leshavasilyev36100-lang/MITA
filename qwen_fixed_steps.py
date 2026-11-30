"""Experiment: skip device-to-host stop checks for fixed-length codec predictor.

Only the internal no-EOS, 15-token, single-batch generation is eligible.
The original Hugging Face loop, logits processors and multinomial remain intact.
"""
import types

class FixedPredictorSteps:
    def __init__(self, model):
        self.predictor = model.model.talker.code_predictor
        self.original_generate = self.predictor.generate
        self.original_check = self.predictor._has_unfinished_sequences
        self.calls = 0
        owner = self
        def generate(predictor, *args, **kwargs):
            config = predictor.generation_config
            eligible = (
                not args and kwargs.get('max_new_tokens') == 15
                and kwargs.get('inputs_embeds') is not None
                and kwargs['inputs_embeds'].shape[0] == 1
                and config.eos_token_id is None
                and config.num_beams == 1 and config.num_return_sequences == 1
                and config.max_time is None and config.stop_strings is None
                and kwargs.get('max_time') is None
                and kwargs.get('num_beams', 1) == 1
                and kwargs.get('num_return_sequences', 1) == 1
                and kwargs.get('stop_strings') is None
                and kwargs.get('eos_token_id') is None
                and not kwargs.get('stopping_criteria')
                and not kwargs.get('synced_gpus', False)
                and 'generation_config' not in kwargs
            )
            if not eligible:
                return owner.original_generate(*args, **kwargs)
            remaining = 15
            def check(_predictor, this_peer_finished, synced_gpus, device):
                nonlocal remaining
                if synced_gpus:
                    raise RuntimeError('Unexpected distributed generation')
                active = remaining > 0
                remaining -= 1
                return active
            predictor._has_unfinished_sequences = types.MethodType(check, predictor)
            try:
                result = owner.original_generate(**kwargs)
                if result.sequences.shape[-1] != 15:
                    raise RuntimeError('Unexpected predictor sequence length')
                owner.calls += 1
                return result
            finally:
                predictor._has_unfinished_sequences = owner.original_check
        self.predictor.generate = types.MethodType(generate, self.predictor)

    def close(self):
        self.predictor.generate = self.original_generate
        self.predictor._has_unfinished_sequences = self.original_check
