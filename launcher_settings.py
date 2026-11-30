"""Audio and follow-up preferences; validates before persisting or applying."""
import tkinter as tk
import time,queue
from launcher_core import audio_parameters,BASE
from qwen_streaming import settings as stream_settings,save_settings as save_stream_settings
from microphone_meter_widget import MicLevelControl
from microphone_preview import MicrophonePreview
BG='#0f111a';PANEL='#191d2b';TEXT='#e9edf7';MUTED='#9da7be';ACCENT='#edabc3'

class SettingsWindow:
    def __init__(self,app):
        self.app=app;self.window=tk.Toplevel(app.root);w=self.window
        w.title('Настройки Миты');w.geometry('600x785');w.minsize(560,760);w.configure(bg=BG);w.transient(app.root)
        self.preview=None;self.preview_peak=None;self.preview_time=0.;self.meter_error='';self._closed=False;self._timer=None
        w.protocol('WM_DELETE_WINDOW',self.close);w.bind('<Destroy>',self.destroyed)
        data=app.audio_settings
        self.threshold=tk.StringVar(value=str(data['mic_threshold']));self.short=tk.BooleanVar(value=data['short_dialogue']);self.seconds=tk.IntVar(value=data['dialogue_seconds']);self.feedback=tk.StringVar()
        self.stream_path=app.history.folder.parent/'launcher_demo_streaming.json' if app.demo else BASE/'qwen_streaming.json'
        self.stream=tk.BooleanVar(value=stream_settings(self.stream_path)['enabled'])
        body=tk.Frame(w,bg=BG);body.pack(fill='both',expand=True,padx=24,pady=20)
        tk.Label(body,text='Микрофон и разговор',bg=BG,fg=TEXT,font=('Segoe UI',18,'bold')).pack(anchor='w',pady=(0,18))
        row=tk.Frame(body,bg=BG);row.pack(fill='x')
        tk.Label(row,text='Порог громкости микрофона',bg=BG,fg=TEXT,font=('Segoe UI',11)).pack(side='left')
        self.threshold_box=tk.Spinbox(row,from_=1,to=32767,increment=100,textvariable=self.threshold,width=8,bg=PANEL,fg=TEXT,insertbackground=TEXT,buttonbackground=PANEL,font=('Segoe UI',11));self.threshold_box.pack(side='right')
        self.meter=MicLevelControl(body,self.threshold);self.meter.pack(fill='x',pady=(8,4))
        self.meter_status=tk.StringVar(value='Нажми «Проверить микрофон», чтобы увидеть уровень.')
        tk.Label(body,textvariable=self.meter_status,bg=BG,fg=MUTED,wraplength=535,justify='left',font=('Segoe UI',9)).pack(fill='x')
        self.preview_button=app.button(body,'Проверить микрофон',self.toggle_preview);self.preview_button.pack(anchor='w',pady=(7,4))
        tk.Label(body,text='Перетащи белую точку: слева тише, справа громче. Жёлтый сигнал ниже порога, зелёный — выше. Нажми «Сохранить», чтобы применить порог.',bg=BG,fg=MUTED,wraplength=535,justify='left',font=('Segoe UI',10)).pack(anchor='w',pady=(5,15))
        self.short_check=tk.Checkbutton(body,text='Короткий диалог после ответа Миты',variable=self.short,command=self.toggle,bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,activeforeground=TEXT,font=('Segoe UI',11));self.short_check.pack(anchor='w')
        tk.Label(body,text='В фоне обращение «Мита» обязательно. Когда галочка включена, после ответа можно некоторое время говорить без имени.',bg=BG,fg=MUTED,wraplength=515,justify='left',font=('Segoe UI',10)).pack(anchor='w',pady=(6,12))
        time_row=tk.Frame(body,bg=BG);time_row.pack(fill='x')
        tk.Label(time_row,text='Время продолжения, секунд',bg=BG,fg=TEXT,font=('Segoe UI',11)).pack(side='left')
        self.seconds_box=tk.Spinbox(time_row,from_=5,to=120,textvariable=self.seconds,width=6,bg=PANEL,fg=TEXT,insertbackground=TEXT,buttonbackground=PANEL,font=('Segoe UI',11));self.seconds_box.pack(side='right')
        self.scale=tk.Scale(body,from_=5,to=120,resolution=1,orient='horizontal',variable=self.seconds,bg=BG,fg=TEXT,troughcolor=PANEL,highlightthickness=0,activebackground=ACCENT,showvalue=False);self.scale.pack(fill='x',pady=(6,8))
        tk.Label(body,text='Отсчёт начинается после окончания озвучки. Начатая вовремя фраза будет дослушана целиком.',bg=BG,fg=MUTED,wraplength=515,justify='left',font=('Segoe UI',10)).pack(anchor='w')
        tk.Checkbutton(body,text='Начинать озвучку Qwen до готовности всей реплики (тест)',variable=self.stream,bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,wraplength=520,justify='left').pack(anchor='w',pady=(10,2))
        tk.Label(body,text='Применится со следующего разговора. Начальный буфер помогает избежать пауз между фрагментами.',bg=BG,fg=MUTED,wraplength=515,justify='left',font=('Segoe UI',9)).pack(anchor='w')
        self.feedback_label=tk.Label(body,textvariable=self.feedback,bg=BG,fg=ACCENT,wraplength=515,justify='left',font=('Segoe UI',10));self.feedback_label.pack(fill='x',pady=(14,10))
        buttons=tk.Frame(body,bg=BG);buttons.pack(side='bottom',fill='x')
        app.button(buttons,'Закрыть',self.close).pack(side='right')
        app.button(buttons,'Сохранить',self.save,primary=True).pack(side='right',padx=8)
        self.toggle()
        self._timer=w.after(50,self.poll_meter)
    def toggle_preview(self):
        if self.preview is not None:self.stop_preview();return
        if self.app.demo:self.meter_status.set('Тест интерфейса: микрофон не включается.');return
        try:
            self.meter_error='';self.preview=MicrophonePreview();self.preview.start()
            self.meter_status.set('Подключаю микрофон для индикатора…')
        except Exception as exc:
            self.meter_error=str(exc);self.stop_preview(clear_error=False);self.meter_status.set('Не удалось подключить микрофон: '+str(exc));self.app.log('[Индикатор микрофона] '+str(exc))
    def stop_preview(self,clear_error=True):
        if self.preview is not None:self.preview.stop();self.preview=None
        self.preview_peak=None;self.preview_time=0.
        if clear_error:self.meter_error=''
    def poll_meter(self):
        if self._closed:return
        active=self.app.conversation is not None and not self.app.conversation.finished.is_set() and self.app.microphone.get()
        if active:
            if self.preview is not None:self.stop_preview()
            self.preview_button.configure(state='disabled',text='Уровень из текущего разговора')
            recent=time.monotonic()-getattr(self.app,'mic_level_time',0)<1.2
            self.meter.set_level(getattr(self.app,'mic_peak',0) if recent else None)
            self.meter_status.set('Сигнал того же микрофона, который слушает Мита.' if recent else 'Микрофон сейчас не слушается: '+self.app.status.get())
        else:
            self.preview_button.configure(state='normal',text='Остановить проверку' if self.preview is not None else 'Проверить микрофон')
            if self.preview is not None:
                try:
                    for _ in range(30):
                        event=self.preview.events.get_nowait()
                        if event.get('type')=='mic_level':self.preview_peak=int(event.get('peak',0));self.preview_time=time.monotonic()
                        elif event.get('type')=='mic_meter_error':
                            self.meter_error=event.get('text','Ошибка входа');self.app.log('[Индикатор микрофона] '+self.meter_error);self.stop_preview(clear_error=False);break
                        elif event.get('type')=='mic_meter_stopped':self.stop_preview(clear_error=False);break
                except queue.Empty:pass
            recent=self.preview_peak is not None and time.monotonic()-self.preview_time<1.2
            self.meter.set_level(self.preview_peak if recent else None)
            self.meter_status.set('Не удалось измерить уровень: '+self.meter_error if self.meter_error else 'Проверка микрофона: только уровень, без записи и распознавания.' if recent else 'Подключаю микрофон…' if self.preview is not None else 'Нажми «Проверить микрофон», чтобы увидеть уровень.')
        self._timer=self.window.after(50,self.poll_meter)
    def destroyed(self,event):
        if event.widget is self.window:self.cleanup()
    def cleanup(self):
        if self._closed:return
        self._closed=True
        if self._timer is not None:
            try:self.window.after_cancel(self._timer)
            except tk.TclError:pass
        self.stop_preview()
    def close(self):self.cleanup();self.window.destroy()
    def toggle(self):
        state='normal' if self.short.get() else 'disabled'
        self.seconds_box.configure(state=state);self.scale.configure(state=state)
    def save(self):
        try:
            data=audio_parameters(dict(mic_threshold=self.threshold.get(),short_dialogue=self.short.get(),dialogue_seconds=self.seconds.get()))
            save_stream_settings(dict(enabled=self.stream.get()),self.stream_path)
            self.app.apply_audio_settings(data)
            self.feedback_label.configure(fg=ACCENT);self.feedback.set('Сохранено. Настройки переданы текущему разговору.' if self.app.conversation and not self.app.conversation.finished.is_set() else 'Сохранено. Настройки применятся при начале разговора.')
        except (ValueError,tk.TclError) as exc:
            self.feedback_label.configure(fg='#ff9fae');self.feedback.set('Проверь значения: порог 1–32767, время 5–120 секунд. '+str(exc))
        except Exception as exc:
            self.feedback_label.configure(fg='#ff9fae');self.feedback.set('Не удалось сохранить: '+str(exc));self.app.report_error(str(exc))
