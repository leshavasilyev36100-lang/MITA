"""Keep the existing model resident; context and retention are reversible."""
import json
from pathlib import Path
BASE=Path(__file__).resolve().parent
LLM_MODELS={
    'qwen2.5:14b':'Qwen2.5 14B — текущая',
    'qwen3:8b-q4_K_M':'Qwen3 8B — без рассуждений',
    'ministral-3:8b-instruct-2512-q4_K_M':'Ministral 3 8B',
    'gemma3:4b-it-q4_K_M':'Gemma 3 4B',
}

_components=BASE/'portable_components.json'
if _components.exists():
    _installed=json.loads(_components.read_text(encoding='utf-8'))
    LLM_MODELS={k:v for k,v in LLM_MODELS.items() if k in _installed['llm_models']}

def selected_model():
    path=BASE/'llm_runtime.json'
    data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    model=data.get('model','qwen2.5:14b')
    if model not in LLM_MODELS:raise ValueError('Неизвестная модель ответа: '+str(model))
    return model

def select_model(model):
    if model not in LLM_MODELS:raise ValueError('Неизвестная модель ответа')
    path=BASE/'llm_runtime.json'
    data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    data['model']=model
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)

def llm_parameters():
    path=BASE/'llm_runtime.json'
    data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    context=data.get('num_ctx',4096);keep=data.get('keep_alive','10m')
    if isinstance(context,bool) or not isinstance(context,int) or not 4096<=context<=8192:raise ValueError('num_ctx must be 4096–8192')
    if keep not in ('10m',0):raise ValueError('keep_alive must be 10m or 0')
    return context,keep

def keep_qwen_on_gpu():
    path=BASE/'llm_runtime.json'
    data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    return bool(data.get('keep_qwen_on_gpu',False))
