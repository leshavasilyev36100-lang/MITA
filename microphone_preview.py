"""Disposable preview process, owned by the settings window."""
import json,os,queue,subprocess,threading
from launcher_core import BASE
from launcher_process import ProcessJob

class MicrophonePreview:
    def __init__(self):self.events=queue.Queue();self.process=None;self.job=None
    def start(self):
        self.stop()
        self.events=queue.Queue()
        env=os.environ.copy();env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
        self.process=subprocess.Popen([str(BASE/'venv/Scripts/python.exe'),'-u',str(BASE/'microphone_meter_worker.py')],cwd=BASE,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
        try:self.job=ProcessJob(self.process)
        except OSError:self.job=None
        process=self.process;events=self.events
        def read():
            for line in process.stdout:
                try:events.put(json.loads(line))
                except ValueError:events.put(dict(type='mic_meter_error',text=line.strip()))
            process.stdout.close()
            events.put(dict(type='mic_meter_stopped'))
        threading.Thread(target=read,daemon=True).start()
    def stop(self):
        process=self.process;job=self.job
        self.process=None;self.job=None
        if process is not None:
            if process.poll() is None:
                if job:job.terminate()
                else:subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            try:process.wait(timeout=1)
            except subprocess.TimeoutExpired:pass
        if job:job.close()
