"""Isolated F5 process. One synthesis per invocation releases GPU memory for Ollama."""
import argparse
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.environ.setdefault('HF_HOME', str(BASE / 'models' / 'hf_cache'))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--request', required=True)
    args = parser.parse_args()
    request = json.loads(Path(args.request).read_text(encoding='utf-8'))
    import torch
    import torchaudio
    import soundfile as sf
    # F5 uses WAV intermediates. SoundFile avoids TorchCodec/FFmpeg DLL coupling
    # in torchaudio >= 2.9 on Windows, including exported game references.
    def load_audio(path, *args, **kwargs):
        audio, sr = sf.read(path, dtype='float32', always_2d=True)
        return torch.from_numpy(audio.T.copy()), sr
    torchaudio.load = load_audio
    from f5_tts.api import F5TTS
    device = request.get('device', 'cuda')
    if device.startswith('cuda'):
        if not torch.cuda.is_available():
            raise RuntimeError('CUDA недоступна в окружении F5')
        # Fail early on an incompatible PyTorch build.
        (torch.ones(4, device=device) + 1).sum().item()
    model = F5TTS(
        model='F5TTS_v1_Base',
        ckpt_file=str(BASE / 'models' / 'f5_russian' / 'model.safetensors'),
        vocab_file=str(BASE / 'models' / 'f5_russian' / 'vocab.txt'),
        device=device,
        hf_cache_dir=str(BASE / 'models' / 'hf_cache'),
    )
    model.infer(ref_file=request['ref_audio'], ref_text=request['ref_text'],
                gen_text=request['text'], file_wave=request['output'],
                nfe_step=request.get('steps', 32), speed=request.get('speed', 1.0),
                seed=request.get('seed', 42))

if __name__ == '__main__':
    main()
