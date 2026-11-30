"""Local JSON-lines workers. Model logs never enter the protocol stream."""
from mita_errors import WorkerError,describe_error
import atexit
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import traceback

BASE = Path(__file__).resolve().parent

def serve(factory, log_name):
    output = sys.stdout
    (BASE / 'temp').mkdir(exist_ok=True)
    log = (BASE / 'temp' / log_name).open('a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = log
    handler = None
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if request.get('op') == 'close':
                break
            start = time.monotonic()
            if handler is None:
                handler = factory()
            result = handler(request)
            reply = {'ok': True, 'result': result, 'seconds': time.monotonic() - start}
        except Exception as exc:
            traceback.print_exc(file=log)
            reply = {'ok': False, 'error': str(exc), 'error_info':describe_error(exc), 'log': str(BASE / 'temp' / log_name)}
        output.write(json.dumps(reply, ensure_ascii=False) + '\n')
        output.flush()

class Worker:
    def __init__(self, script, python=None):
        self.script = script
        self.python = str(python or BASE / 'venv_f5/Scripts/python.exe')
        self.process = None
        self.lock = threading.Lock()
        self.lines = queue.Queue()
        atexit.register(self.close)

    def _start(self):
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        self.process = subprocess.Popen(
            [self.python, '-u', str(BASE / self.script)],
            cwd=BASE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding='utf-8',
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.lines = queue.Queue()
        process, lines = self.process, self.lines
        def read():
            for line in process.stdout:
                lines.put(line)
            lines.put(None)
        threading.Thread(target=read, daemon=True).start()

    def call(self, request, timeout=300):
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                self._start()
            try:
                self.process.stdin.write(json.dumps(request, ensure_ascii=False) + '\n')
                self.process.stdin.flush()
                line = self.lines.get(timeout=timeout)
                if line is None:
                    raise RuntimeError(f'Процесс {self.script} завершился; проверьте журнал в temp')
                result = json.loads(line)
                if not result['ok']:
                    info=result.get('error_info',{})
                    raise WorkerError(f"{result['error']}; журнал: {result['log']}",code=info.get('code','worker_error'),retryable=info.get('retryable',False),worker=self.script,log=result['log'])
                return result
            except (queue.Empty, BrokenPipeError) as exc:
                self.close()
                raise WorkerError(f'Нет ответа от {self.script}',code='timeout' if isinstance(exc,queue.Empty) else 'connection',retryable=True,worker=self.script) from exc

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()
            process.wait(timeout=3)
        except Exception:
            process.kill()
            process.wait()
