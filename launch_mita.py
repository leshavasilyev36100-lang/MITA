"""Windows shortcut entry point: start Ollama, wait for readiness, run Mita."""
import argparse
import ctypes
from ctypes import wintypes
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

BASE = Path(__file__).resolve().parent
from llm_runtime import selected_model
MODEL = selected_model()
PYTHON = BASE / 'venv/Scripts/python.exe'
LOGS = BASE / 'logs'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def find_ollama():
    candidates = [BASE / 'runtime/ollama/ollama.exe', Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/Ollama/ollama.exe',
                  Path('C:/Program Files/Ollama/ollama.exe')]
    found = shutil.which('ollama')
    if found:
        candidates.append(Path(found))
    return next((path for path in candidates if path.is_file()), None)

def status():
    try:
        with OPENER.open(os.environ.get('OLLAMA_HOST', 'http://127.0.0.1:11434').rstrip('/') + '/api/tags', timeout=2) as response:
            data = json.load(response)
        return data if isinstance(data.get('models'), list) else None
    except (OSError, ValueError):
        return None

def ensure_ollama(stop_event=None):
    if stop_event is not None and stop_event.is_set():return
    current = status()
    if current is None:
        executable = find_ollama()
        if executable is None:
            raise RuntimeError('Не найден ollama.exe. Установите Ollama или добавьте её в PATH.')
        environment = os.environ.copy()
        models = BASE / 'ollama_models'
        if models.is_dir():
            environment['OLLAMA_MODELS'] = str(models)
        environment['OLLAMA_HOST'] = os.environ.get('OLLAMA_HOST', 'http://127.0.0.1:11434')
        logging.info('Starting Ollama: %s; models=%s', executable, environment.get('OLLAMA_MODELS'))
        with (LOGS / 'ollama.log').open('ab', buffering=0) as output:
            process = subprocess.Popen([str(executable), 'serve'], cwd=BASE, env=environment,
                stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.is_set():return
            current = status()
            if current is not None:
                break
            if process.poll() is not None:
                raise RuntimeError('Ollama не запустилась. Подробности: ' + str(LOGS / 'ollama.log'))
            time.sleep(.5)
        if current is None:
            raise RuntimeError('Ollama не ответила за две минуты. Подробности: ' + str(LOGS / 'ollama.log'))
    names = [item.get('name') for item in current['models']]
    if MODEL not in names:
        raise RuntimeError(f'В запущенной Ollama нет модели {MODEL}. Найдены: {names}. '
                           f'Проверьте папку моделей: {BASE / "ollama_models"}.')
    logging.info('Ollama ready; model %s is available', MODEL)

def focus_mita():
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    window = user32.FindWindowW(None, 'Мита — лаунчер') or user32.FindWindowW(None, 'Чат с Митой')
    if window:
        user32.ShowWindow(window, 9)
        user32.SetForegroundWindow(window)
    else:
        user32.MessageBoxW(None, 'Мита уже запускается. Дождитесь открытия окна.', 'Мита', 0x40)

def launch():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.set_last_error(0)
    mutex = kernel.CreateMutexW(None, False, 'Local\\MitaAssistantLauncher')
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    exists = ctypes.get_last_error() == 183
    try:
        if exists:
            focus_mita()
            return
        if not PYTHON.is_file() or not (BASE / 'mita_launcher.py').is_file():
            raise RuntimeError('Не найдены Python или mita_launcher.py в папке ' + str(BASE))
        environment = os.environ.copy()
        environment.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
        logging.info('Starting Mita')
        with (LOGS / 'mita.log').open('ab', buffering=0) as output:
            process = subprocess.Popen([str(PYTHON), '-u', str(BASE / 'mita_launcher.py')],
                cwd=BASE, env=environment, stdout=output, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW)
            code = process.wait()
        logging.info('Mita exited with code %s', code)
        if code:
            raise RuntimeError('Мита завершилась с ошибкой. Подробности: ' + str(LOGS / 'mita.log'))
    finally:
        kernel.CloseHandle(mutex)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Inspect paths and server without launching anything')
    parser.add_argument('--prepare', action='store_true', help='Start/check Ollama only, without opening Mita or microphone')
    args = parser.parse_args()
    if args.check:
        data = status()
        print(json.dumps({'base':str(BASE), 'python_exists':PYTHON.is_file(),
            'ollama':str(find_ollama()), 'server_ready':data is not None,
            'models':[m.get('name') for m in data['models']] if data else []},ensure_ascii=False))
        return
    LOGS.mkdir(exist_ok=True)
    logging.basicConfig(filename=LOGS / 'startup.log', encoding='utf-8',
                        level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        if args.prepare:
            ensure_ollama()
            print('Ollama ready; Qwen available')
        else:
            launch()
    except Exception as exc:
        logging.exception('Launch failed')
        if args.prepare:
            raise
        ctypes.windll.user32.MessageBoxW(None, str(exc), 'Не удалось запустить Миту', 0x10)
        sys.exit(1)

if __name__ == '__main__':
    main()
