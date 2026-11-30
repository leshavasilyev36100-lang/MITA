"""Own only this session's process tree; stop never kills shared Ollama."""
import ctypes,json,os,subprocess,threading,traceback
from ctypes import wintypes
from launcher_core import BASE,History,stamp,audio_parameters

class ProcessJob:
    def __init__(self,process):
        class Basic(ctypes.Structure):
            _fields_=[('ProcessTime',ctypes.c_longlong),('JobTime',ctypes.c_longlong),('Flags',wintypes.DWORD),('MinWS',ctypes.c_size_t),('MaxWS',ctypes.c_size_t),('Active',wintypes.DWORD),('Affinity',ctypes.c_size_t),('Priority',wintypes.DWORD),('Scheduling',wintypes.DWORD)]
        class IO(ctypes.Structure):_fields_=[(name,ctypes.c_ulonglong) for name in ['ReadOp','WriteOp','OtherOp','ReadBytes','WriteBytes','OtherBytes']]
        class Extended(ctypes.Structure):_fields_=[('Basic',Basic),('IO',IO),('ProcessMem',ctypes.c_size_t),('JobMem',ctypes.c_size_t),('PeakProcessMem',ctypes.c_size_t),('PeakJobMem',ctypes.c_size_t)]
        k=ctypes.WinDLL('kernel32',use_last_error=True);self.kernel=k;self.handle=None
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR];k.CreateJobObjectW.restype=wintypes.HANDLE
        k.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD];k.SetInformationJobObject.restype=wintypes.BOOL
        k.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE];k.AssignProcessToJobObject.restype=wintypes.BOOL
        k.CloseHandle.argtypes=[wintypes.HANDLE];k.CloseHandle.restype=wintypes.BOOL
        k.TerminateJobObject.argtypes=[wintypes.HANDLE,wintypes.UINT];k.TerminateJobObject.restype=wintypes.BOOL
        handle=k.CreateJobObjectW(None,None)
        if not handle:raise ctypes.WinError(ctypes.get_last_error())
        info=Extended();info.Basic.Flags=0x2000 # KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(handle,9,ctypes.byref(info),ctypes.sizeof(info)) or not k.AssignProcessToJobObject(handle,wintypes.HANDLE(int(process._handle))):
            error=ctypes.get_last_error();k.CloseHandle(handle);raise ctypes.WinError(error)
        self.handle=handle
    def terminate(self):
        if self.handle:self.kernel.TerminateJobObject(self.handle,1)
    def close(self):
        if self.handle:self.kernel.CloseHandle(self.handle);self.handle=None

class Conversation:
    def __init__(self,events,history=None,demo=False):
        self.events=events;self.history=history or History();self.demo=demo
        self.process=None;self.job=None;self.stop_event=threading.Event();self.finished=threading.Event();self.lock=threading.Lock()
        self.sid=None
    def send(self,kind,**data):self.events.put(dict(type=kind,**data))
    def start(self,backend,microphone,require_wake_word=True,**audio):
        self.require_wake_word=bool(require_wake_word)
        self.audio=audio_parameters(audio)
        self.sid=self.history.create(backend,microphone,require_wake_word,self.audio)
        threading.Thread(target=self._run,args=(backend,microphone),daemon=True).start()
        return self.sid
    def _run(self,backend,microphone):
        code=None
        try:
            if not self.demo:
                from launch_mita import ensure_ollama,LOGS
                LOGS.mkdir(exist_ok=True)
                self.send('status',text='Проверяю Ollama')
                ensure_ollama(stop_event=self.stop_event)
            if self.stop_event.is_set():return
            args=[str(BASE/'venv/Scripts/python.exe'),'-u',str(BASE/'launcher_engine.py'),'--tts',backend,'--session',self.sid,'--history-dir',str(self.history.folder)]
            if not microphone:args.append('--no-microphone')
            if self.require_wake_word:args.append('--require-wake-word')
            args.extend(['--mic-threshold',str(self.audio['mic_threshold']),'--dialogue-seconds',str(self.audio['dialogue_seconds']),'--short-dialogue' if self.audio['short_dialogue'] else '--no-short-dialogue'])
            if self.demo:args.append('--demo')
            env=os.environ.copy();env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
            with self.lock:
                if self.stop_event.is_set():return
                self.process=subprocess.Popen(args,cwd=BASE,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
                try:self.job=ProcessJob(self.process)
                except OSError as exc:self.send('log',text='[Контроль процессов] '+str(exc))
                self.process.stdin.write(json.dumps(dict(op='configure',audio=self.audio),ensure_ascii=False)+'\n');self.process.stdin.flush()
            logs=BASE/'logs';logs.mkdir(exist_ok=True)
            with (logs/('session_'+self.sid+'.log')).open('a',encoding='utf-8',buffering=1) as file:
                for line in self.process.stdout:
                    if line.startswith('MITA_EVENT '):
                        try:
                            event=json.loads(line[len('MITA_EVENT '):])
                            if event.get('type')=='mic_level':self.events.put(event);continue
                        except ValueError:pass
                    file.write(line)
                    if line.startswith('MITA_EVENT '):
                        try:self.events.put(json.loads(line[len('MITA_EVENT '):]));continue
                        except ValueError:pass
                    self.send('log',text=line.rstrip())
            code=self.process.wait()
            if code and not self.stop_event.is_set():self.send('error',text=f'Процесс разговора завершился с кодом {code}. Подробности в журнале.')
        except Exception as exc:
            if not self.stop_event.is_set():self.send('error',text=str(exc));self.send('log',text=traceback.format_exc())
        finally:
            if self.job:self.job.close()
            for stream in (getattr(self.process,'stdin',None),getattr(self.process,'stdout',None)):
                if stream:
                    try:stream.close()
                    except OSError:pass
            self.history.append(self.sid,dict(type='closed',time=stamp(),exit_code=code,stopped=self.stop_event.is_set()))
            self.finished.set();self.send('finished',text='Разговор завершён',session=self.sid)
    def text(self,text):
        with self.lock:
            if self.process is None or self.process.poll() is not None:raise RuntimeError('Разговор ещё не готов')
            self.process.stdin.write(json.dumps(dict(op='text',text=text),ensure_ascii=False)+'\n');self.process.stdin.flush()
    def configure(self,data):
        audio=audio_parameters(data)
        with self.lock:
            self.audio=audio
            if self.process is None:return
            if self.process.poll() is not None:return
            self.process.stdin.write(json.dumps(dict(op='configure',audio=audio),ensure_ascii=False)+'\n');self.process.stdin.flush()
    def stop(self):
        self.stop_event.set()
        with self.lock:
            process=self.process
            if process is not None and process.poll() is None:
                try:process.stdin.write('{"op":"stop"}\n');process.stdin.flush()
                except (OSError,ValueError):pass
        def watchdog():
            if self.finished.wait(5):return
            if process is not None and process.poll() is None:
                self.send('log',text='[Остановка] Завершаю оставшиеся процессы этого разговора.')
                if self.job:self.job.terminate()
                else:subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=watchdog,daemon=True).start()
