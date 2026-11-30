"""Non-recording portable dependency and model-path check."""
from pathlib import Path
import sys,json,subprocess,os
BASE=Path(__file__).resolve().parent
def main():
 rows=[]
 for env,statement in [
  ('venv',"import tkinter,numpy,soundfile,sounddevice,chromadb,requests; t=tkinter.Tk();t.withdraw();t.update();t.destroy()"),
  ('venv_qwen3',"import torch,qwen_tts,transformers,soundfile; assert torch.cuda.is_available(); x=torch.ones(4,device='cuda'); assert x.sum().item()==4"),
  ('venv_f5',"import torch,torchaudio,soundfile,numpy,scipy; assert torch.cuda.is_available(); import sys; from pathlib import Path; sys.path.insert(0,str(Path.cwd()/'venv/Lib/site-packages')); from rvc_python.infer import RVCInference"),
  ('venv_asr',"import torch,faster_whisper,ctranslate2; assert torch.cuda.is_available()")]:
  python=BASE/env/'Scripts/python.exe'
  print('Checking '+env+'...',flush=True)
  if not python.is_file():rows.append(dict(component=env,ok=False,error='Python missing'));continue
  script="import sys,json; "+statement+"; print(json.dumps({'python':sys.executable,'sys_path':sys.path,'cuda':getattr(globals().get('torch'),'__version__',None)}))"
  p=subprocess.run([str(python),'-c',script],cwd=BASE,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
  rows.append(dict(component=env,ok=p.returncode==0,stdout=p.stdout[-4000:],stderr=p.stderr[-2000:]))
 for name in ['models/Mita.pth','models/Mita.index','models/qwen3_customvoice/config.json','models/faster_whisper_small/model.bin','models/chroma_embedding/onnx/model.onnx','runtime/ollama/ollama.exe']:
  rows.append(dict(component=name,ok=(BASE/name).is_file()))
 result=dict(ok=all(r['ok'] for r in rows),base=str(BASE),checks=rows)
 report=BASE/'packaging/check.json';report.parent.mkdir(exist_ok=True);report.write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf-8')
 print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
