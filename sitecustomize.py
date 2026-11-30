import os,sys
from pathlib import Path
_root=Path(__file__).resolve().parent
if (_root/'runtime/python310').is_dir():
 os.environ['TCL_LIBRARY']=str(_root/'runtime/python310/tcl/tcl8.6')
 os.environ['TK_LIBRARY']=str(_root/'runtime/python310/tcl/tk8.6')
 os.environ['OLLAMA_HOST']='http://127.0.0.1:11435'
 os.environ['OLLAMA_MODELS']=str(_root/'ollama_models')
 os.environ['HF_HUB_OFFLINE']='1'
 os.environ['TOKENIZERS_PARALLELISM']='false'
 if Path(sys.executable).parents[1].name=='venv_asr':
  sys.path.append(str(_root/'venv_qwen3/Lib/site-packages'))
