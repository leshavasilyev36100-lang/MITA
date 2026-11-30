"""Headless bridge: existing assistant logic, JSON events, persistent history."""
import argparse,json,queue,sys,threading,traceback,time
from launcher_core import History,stamp,audio_parameters
PREFIX='MITA_EVENT '

def main():
    p=argparse.ArgumentParser();p.add_argument('--tts',required=True,choices=['qwen','f5','edge','silero']);p.add_argument('--session',required=True);p.add_argument('--no-microphone',action='store_true');p.add_argument('--demo',action='store_true');p.add_argument('--history-dir');p.add_argument('--require-wake-word',action='store_true')
    p.add_argument('--mic-threshold',type=int,default=2000);p.add_argument('--dialogue-seconds',type=int,default=30);p.add_argument('--short-dialogue',action=argparse.BooleanOptionalAction,default=True)
    args=p.parse_args();history=History(args.history_dir);history.path(args.session)
    audio=audio_parameters(vars(args))
    stopped=threading.Event();inputs=queue.Queue();runtime_changes=queue.Queue();lock=threading.Lock()
    def emit(kind,**data):
        event=dict(type=kind,time=stamp(),**data)
        if kind in ('message','error','ended','timings','warmup','settings_applied','turn_metrics','action_result'):history.append(args.session,event)
        with lock:print(PREFIX+json.dumps(event,ensure_ascii=False),flush=True)
    class Bridge:
        events=queue.Queue()
        def action_result(self,data):emit('action_result',data=data)
        def event_state(self,data):emit('event_state',data=data)
        def add_message(self,name,text):
            if 'ошиб' in name.lower():emit('error',text=text)
            else:emit('message',name=name,text=text)
        def set_status(self,text):emit('status',text=text)
        def turn_metrics(self,data):emit('turn_metrics',data=data)
        def timings(self,data):emit('timings',data=data)
        def memory_status(self,data):emit('memory_status',data=data)
        def warmup_status(self,data):emit('warmup',data=data)
        def settings_applied(self,data):emit('settings_applied',data=data)
        def mic_level(self,peak):emit('mic_level',peak=int(peak))
        def dialogue_state(self,data):emit('dialogue_state',data=data)
    def controls():
        # A blocking TextIO stdin read on a background thread can deadlock
        # native NumPy/OpenBLAS DLL initialization on Windows. Poll the pipe
        # and consume only available bytes instead; never hold a CRT input
        # lock while model libraries are importing.
        import os,ctypes,msvcrt
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.PeekNamedPipe.argtypes=[wintypes.HANDLE,ctypes.c_void_p,wintypes.DWORD,ctypes.c_void_p,ctypes.POINTER(wintypes.DWORD),ctypes.c_void_p]
        kernel.PeekNamedPipe.restype=wintypes.BOOL
        descriptor=sys.stdin.fileno();handle=wintypes.HANDLE(msvcrt.get_osfhandle(descriptor));buffer=b''
        while not stopped.is_set():
            available=wintypes.DWORD()
            if not kernel.PeekNamedPipe(handle,None,0,None,ctypes.byref(available),None):break
            if not available.value:
                stopped.wait(.05);continue
            chunk=os.read(descriptor,min(available.value,65536))
            if not chunk:break
            buffer+=chunk
            while b'\n' in buffer:
                line,buffer=buffer.split(b'\n',1)
                command_line(line)
        stopped.set()

    def command_line(line):
        try:
            command=json.loads(line)
            if command.get('op')=='stop':
                stopped.set()
                if not args.demo:
                    try:
                        import sounddevice as sd
                        sd.stop()
                    except Exception:pass
            elif command.get('op')=='text':
                text=str(command.get('text','')).strip()
                if text:inputs.put(text[:8000] if args.demo else (text[:8000],time.monotonic()))
            elif command.get('op')=='configure':
                data=audio_parameters(command.get('audio',{}))
                if args.demo:emit('settings_applied',data=data)
                else:runtime_changes.put(data)
        except Exception as exc:emit('error',text='Команда управления: '+str(exc))
    threading.Thread(target=controls,daemon=True).start()
    voice=None;assistant=None
    try:
        if args.demo:
            emit('status',text='Тест интерфейса: микрофон и модели не запускаются')
            emit('ready')
            while not stopped.is_set():
                try:text=inputs.get(timeout=.1)
                except queue.Empty:continue
                emit('message',name='Ты',text=text)
                emit('message',name='Мита',text='Сообщение получено. Это проверка интерфейса без нейросетей.')
                print('[Тест] Журнал подключён.',flush=True)
        else:
            emit('status',text='Подключаю память и голос')
            from voice_router import VoiceRouter
            from assistant import MitaAssistant
            if stopped.is_set():return
            voice=VoiceRouter(args.tts)
            assistant=MitaAssistant(Bridge(),voice=voice,stop_event=stopped,text_input=inputs,microphone=not args.no_microphone,session_id=args.session,require_wake_word=True,settings_updates=runtime_changes,**audio)
            if stopped.is_set():return
            if not assistant.startup_warmup():return
            if stopped.is_set():return
            emit('ready')
            assistant.run_cycle()
    except Exception as exc:
        if not stopped.is_set():
            emit('error',text=str(exc));traceback.print_exc()
    finally:
        if voice is not None:voice.close()
        if assistant is not None:assistant.release_llm()
        emit('ended',text='Разговор завершён')

if __name__=='__main__':main()
