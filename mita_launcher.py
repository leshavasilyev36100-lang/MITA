"""Mita desktop launcher. UI stays responsive while isolated workers run."""
from mita_diagnostics import format_turn_summary
import argparse,json,os,queue,re,shutil,threading,traceback,logging,time
import tkinter as tk
from tkinter import ttk,scrolledtext,filedialog
from datetime import datetime
from launcher_core import BASE,ENGINES,History,settings,save_settings,audio_parameters
from launcher_process import Conversation
from llm_runtime import LLM_MODELS,selected_model,select_model

BG='#0f111a';PANEL='#191d2b';TEXT='#e9edf7';MUTED='#9da7be';ACCENT='#edabc3';FIELD='#121622'

class Launcher:
    def __init__(self,root,demo=False):
        self.root=root;self.demo=demo;self.events=queue.Queue();self.conversation=None
        self.closing=False;self.ready=False;self.log_lines=[];self.errors=0;self.history_ids=[];self.selected_history=None
        self.mic_peak=0;self.mic_level_time=0.
        self.dialogue_deadline=None;self.dialogue_enabled=True
        self.history=History(BASE/'temp/launcher_demo_history' if demo else None)
        config=dict(tts='edge',microphone=False,require_wake_word=False) if demo else self.load_config()
        self.audio_settings=audio_parameters(config);self.settings_dialog=None
        root.title('Мита — лаунчер');root.geometry('1160x820');root.minsize(980,780);root.configure(bg=BG)
        self.turn_time=tk.StringVar(value='Цикл: ещё нет замеров')
        self.status=tk.StringVar(value='Готов к запуску');self.last_time=tk.StringVar(value='—');self.error_count=tk.StringVar(value='Ошибок: 0')
        self.backend=tk.StringVar(value=ENGINES[config['tts']][0]);self.microphone=tk.BooleanVar(value=config['microphone']);self.only_errors=tk.BooleanVar(value=False)
        self.input_hint=tk.StringVar()
        self.dialogue_timer=tk.StringVar(value='Короткий диалог: разговор не запущен')
        self.llm_choice=tk.StringVar(value=LLM_MODELS[selected_model()])
        self.style();self.build();self.backend_changed();self.refresh_history()
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(100,self.poll)
        if demo:self.log('Тестовый режим: нейросети, Ollama и микрофон не запускаются.')

    def load_config(self):
        try:return settings()
        except (OSError,ValueError) as exc:
            self.events.put(dict(type='error',text='Настройки лаунчера: '+str(exc)))
            return dict(tts='edge',microphone=True,require_wake_word=True)

    def style(self):
        s=ttk.Style();s.theme_use('clam')
        s.configure('.',font=('Segoe UI',10),background=PANEL,foreground=TEXT)
        s.configure('TNotebook',background=BG,borderwidth=0)
        s.configure('TNotebook.Tab',background=PANEL,foreground=MUTED,padding=(20,12))
        s.map('TNotebook.Tab',background=[('selected','#2d2639')],foreground=[('selected',ACCENT)])
        s.configure('TCombobox',fieldbackground=FIELD,background='#30354b',foreground=TEXT,arrowcolor=ACCENT,padding=8)
        s.map('TCombobox',fieldbackground=[('readonly',FIELD)],foreground=[('readonly',TEXT)])
        s.configure('Treeview',background=FIELD,fieldbackground=FIELD,foreground=TEXT,rowheight=42,borderwidth=0)
        s.map('Treeview',background=[('selected','#3b2d44')],foreground=[('selected',TEXT)])

    def label(self,parent,text,**kw):return tk.Label(parent,text=text,bg=kw.pop('bg',PANEL),fg=kw.pop('fg',TEXT),font=kw.pop('font',('Segoe UI',10)),**kw)
    def button(self,parent,text,command,primary=False,danger=False):
        color=ACCENT if primary else '#482b39' if danger else '#282e42'
        b=tk.Button(parent,text=text,command=command,bg=color,fg=BG if primary else TEXT,activebackground='#f5c4d7' if primary else '#3b435b',activeforeground=BG if primary else TEXT,disabledforeground='#72788c',relief='flat',bd=0,font=('Segoe UI',10,'bold'),cursor='hand2',padx=14,pady=11)
        return b
    def text_box(self,parent):
        box=scrolledtext.ScrolledText(parent,wrap='word',bg=FIELD,fg=TEXT,insertbackground=TEXT,selectbackground='#49334d',font=('Segoe UI',11),relief='flat',bd=0,padx=20,pady=18,state='disabled')
        box.tag_configure('Ты',foreground='#9ec8ff',font=('Segoe UI',11,'bold'))
        box.tag_configure('Мита',foreground=ACCENT,font=('Segoe UI',11,'bold'))
        box.tag_configure('system',foreground=MUTED,font=('Segoe UI',10))
        box.tag_configure('error',foreground='#ff9fae')
        return box

    def build(self):
        top=tk.Frame(self.root,bg=BG);top.pack(fill='x',padx=26,pady=(22,18))
        self.label(top,'МИТА',bg=BG,font=('Segoe UI',25,'bold')).pack(side='left')
        self.label(top,'Личное пространство для разговора',bg=BG,fg=MUTED).pack(side='left',padx=22,pady=(8,0))
        self.label(top,'●  '+('ТЕСТ ИНТЕРФЕЙСА' if self.demo else 'ЛАУНЧЕР'),bg=BG,fg=ACCENT,font=('Segoe UI',9,'bold')).pack(side='right')
        self.button(top,'Папка проекта ↗',lambda:self.open_folder(BASE)).pack(side='right',padx=18)
        body=tk.Frame(self.root,bg=BG);body.pack(fill='both',expand=True,padx=24,pady=(0,20))
        side=tk.Frame(body,bg=PANEL,width=270);side.pack(side='left',fill='y',padx=(0,18));side.pack_propagate(False)
        controls=tk.Frame(side,bg=PANEL);controls.pack(fill='both',expand=True,padx=18,pady=20)
        self.label(controls,'ГОЛОС',fg=MUTED,font=('Segoe UI',9,'bold')).pack(anchor='w',pady=(0,10))
        self.combo=ttk.Combobox(controls,textvariable=self.backend,values=[v[0] for v in ENGINES.values()],state='readonly',width=24)
        self.combo.pack(fill='x');self.combo.bind('<<ComboboxSelected>>',self.backend_changed)
        self.description=self.label(controls,'',fg=MUTED,wraplength=220,justify='left');self.description.pack(anchor='w',pady=(12,12))
        self.mic=tk.Checkbutton(controls,text='Слушать микрофон',variable=self.microphone,command=self.persist,bg=PANEL,fg=TEXT,selectcolor=FIELD,activebackground=PANEL,activeforeground=TEXT,font=('Segoe UI',10),anchor='w')
        self.mic.pack(fill='x')
        self.settings_button=self.button(controls,'Настройки',self.show_settings);self.settings_button.pack(fill='x',pady=(7,0))
        tk.Label(controls,textvariable=self.input_hint,bg=PANEL,fg=MUTED,wraplength=220,justify='left',font=('Segoe UI',10)).pack(anchor='w',pady=(4,14))
        self.start_button=self.button(controls,'Начать разговор',self.start,primary=True);self.start_button.pack(fill='x',pady=(0,8))
        self.stop_button=self.button(controls,'Завершить разговор',self.stop,danger=True);self.stop_button.pack(fill='x');self.stop_button.configure(state='disabled')
        tk.Frame(controls,height=1,bg='#30354a').pack(fill='x',pady=18)
        self.label(controls,'СОСТОЯНИЕ',fg=MUTED,font=('Segoe UI',9,'bold')).pack(anchor='w')
        tk.Label(controls,textvariable=self.status,bg=PANEL,fg=ACCENT,font=('Segoe UI',11,'bold'),wraplength=220,justify='left').pack(anchor='w',pady=(8,12))
        self.label(controls,'Последняя озвучка',fg=MUTED).pack(anchor='w')
        tk.Label(controls,textvariable=self.last_time,bg=PANEL,fg=TEXT,font=('Segoe UI',18,'bold')).pack(anchor='w',pady=(5,14))
        tk.Label(controls,textvariable=self.turn_time,bg=PANEL,fg=TEXT,font=('Segoe UI',9),wraplength=220,justify='left').pack(anchor='w')
        tk.Label(controls,textvariable=self.error_count,bg=PANEL,fg=MUTED,font=('Segoe UI',10)).pack(anchor='w')
        self.tabs=ttk.Notebook(body);self.tabs.pack(side='left',fill='both',expand=True)
        self.chat_tab=tk.Frame(self.tabs,bg=BG);self.history_tab=tk.Frame(self.tabs,bg=BG);self.log_tab=tk.Frame(self.tabs,bg=BG)
        self.tabs.add(self.chat_tab,text='Диалог');self.tabs.add(self.history_tab,text='История')
        self.memory_tab=tk.Frame(self.tabs,bg=BG);self.tabs.add(self.memory_tab,text='Память');self.tabs.add(self.log_tab,text='Журнал')
        self.event_tab=tk.Frame(self.tabs,bg=BG);self.tabs.add(self.event_tab,text='События')
        self.action_tab=tk.Frame(self.tabs,bg=BG);self.tabs.add(self.action_tab,text='Действия')
        from action_panel import ActionPanel
        self.action_panel=ActionPanel(self,self.action_tab,BASE/'temp/launcher_demo_actions.sqlite3' if self.demo else None)
        from event_panel import EventPanel
        self.event_panel=EventPanel(self,self.event_tab,BASE/'temp/launcher_demo_events.sqlite3' if self.demo else None)
        from memory_panel import MemoryPanel
        self.memory_panel=MemoryPanel(self,self.memory_tab,BASE/'temp/launcher_demo_memory.sqlite3' if self.demo else None)
        model_row=tk.Frame(self.chat_tab,bg=BG);model_row.pack(fill='x',pady=(10,0))
        self.label(model_row,'Модель ответа',bg=BG,fg=MUTED).pack(side='left',padx=(0,12))
        self.llm_combo=ttk.Combobox(model_row,textvariable=self.llm_choice,values=list(LLM_MODELS.values()),state='readonly',width=33)
        self.llm_combo.pack(side='left');self.llm_combo.bind('<<ComboboxSelected>>',self.llm_changed)
        self.label(model_row,'Со следующего разговора',bg=BG,fg=MUTED,font=('Segoe UI',9)).pack(side='left',padx=10)
        self.dialogue_label=tk.Label(self.chat_tab,textvariable=self.dialogue_timer,bg=PANEL,fg=MUTED,font=('Segoe UI',11,'bold'),anchor='w',padx=14,pady=10)
        self.dialogue_label.pack(fill='x',pady=(12,0))
        self.chat=self.text_box(self.chat_tab);self.chat.pack(fill='both',expand=True,pady=(8,10))
        self.add_text(self.chat,'Система','Выбери голос и начни разговор. Первый ответ требует прогрева моделей.')
        inputrow=tk.Frame(self.chat_tab,bg=BG);inputrow.pack(fill='x')
        self.entry=tk.Entry(inputrow,bg=PANEL,fg=TEXT,insertbackground=ACCENT,relief='flat',font=('Segoe UI',11));self.entry.pack(side='left',fill='x',expand=True,ipady=12,padx=(0,10));self.entry.bind('<Return>',lambda e:self.submit())
        self.send_button=self.button(inputrow,'Отправить',self.submit);self.send_button.pack(side='right');self.send_button.configure(state='disabled')
        self.label(self.chat_tab,'Выбор голоса применяется к новому разговору. История сохраняется автоматически.',bg=BG,fg=MUTED,font=('Segoe UI',9)).pack(anchor='w',pady=(8,0))
        histbar=tk.Frame(self.history_tab,bg=BG);histbar.pack(fill='x',pady=12)
        self.button(histbar,'Обновить',self.refresh_history).pack(side='left')
        self.button(histbar,'Сохранить в TXT',self.export_history).pack(side='right')
        self.sessions=ttk.Treeview(self.history_tab,columns=('date','voice'),show='headings',height=4,selectmode='browse')
        self.sessions.heading('date',text='Разговор');self.sessions.heading('voice',text='Голос / сообщения');self.sessions.column('date',width=350);self.sessions.column('voice',width=230)
        self.sessions.pack(fill='x');self.sessions.bind('<<TreeviewSelect>>',self.choose_history)
        self.history_text=self.text_box(self.history_tab);self.history_text.pack(fill='both',expand=True,pady=(10,0))
        logbar=tk.Frame(self.log_tab,bg=BG);logbar.pack(fill='x',pady=12)
        tk.Checkbutton(logbar,text='Только ошибки',variable=self.only_errors,command=self.render_log,bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,activeforeground=TEXT).pack(side='left')
        self.button(logbar,'Очистить экран',self.clear_log).pack(side='right')
        self.button(logbar,'Папка журналов ↗',lambda:self.open_folder(BASE/'logs')).pack(side='right',padx=8)
        self.button(logbar,'Проверить установку',self.diagnostics).pack(side='right')
        self.log_box=self.text_box(self.log_tab);self.log_box.configure(font=('Consolas',10));self.log_box.pack(fill='both',expand=True)
        self.label(self.log_tab,'Полные журналы остаются в папке logs. Очистка экрана не удаляет файлы.',bg=BG,fg=MUTED,font=('Segoe UI',9)).pack(anchor='w',pady=(8,0))

    def backend_key(self):return next(k for k,v in ENGINES.items() if v[0]==self.backend.get())
    def llm_changed(self,event=None):
        model=next(k for k,v in LLM_MODELS.items() if v==self.llm_choice.get())
        if not self.demo:
            try:select_model(model)
            except Exception as exc:self.report_error('Не удалось выбрать модель ответа: '+str(exc))
    def backend_changed(self,event=None):
        self.description.configure(text=ENGINES[self.backend_key()][1]);self.persist()
    def update_input_hint(self):
        self.input_hint.set('Можно писать без микрофона.' if not self.microphone.get() else f"В фоне — «Мита». После ответа — {self.audio_settings['dialogue_seconds']} с без имени." if self.audio_settings['short_dialogue'] else 'Говори «Мита» в каждой фразе.')
    def persist(self):
        self.update_input_hint()
        if self.demo:return
        try:save_settings(dict(tts=self.backend_key(),microphone=self.microphone.get(),require_wake_word=True,**self.audio_settings))
        except OSError as exc:self.report_error('Не удалось сохранить настройки: '+str(exc))
    def show_settings(self):
        if self.settings_dialog and self.settings_dialog.window.winfo_exists():self.settings_dialog.window.lift();return
        from launcher_settings import SettingsWindow
        self.settings_dialog=SettingsWindow(self)
    def apply_audio_settings(self,data):
        values=audio_parameters(data)
        # Persist first: failed disk writes must not masquerade as saved settings.
        if not self.demo:save_settings(dict(tts=self.backend_key(),microphone=self.microphone.get(),require_wake_word=True,**values))
        self.audio_settings=values;self.update_input_hint()
        if self.conversation and not self.conversation.finished.is_set():self.conversation.configure(values)
    def preflight(self,backend):
        required=[BASE/'venv/Scripts/python.exe',BASE/'models/Mita.pth',BASE/'launcher_engine.py']
        required.append(BASE/'venv_f5/Scripts/python.exe')
        if backend=='qwen':required.extend([BASE/'venv_qwen3/Scripts/python.exe',BASE/'models/qwen3_customvoice/model.safetensors'])
        if backend=='f5':required.extend([BASE/'venv_f5/Scripts/python.exe',BASE/'references/neutral.wav'])
        if backend=='edge':required.append(BASE/'vendor_edge/edge_tts/__init__.py')
        if backend=='silero':required.extend([BASE/'models/silero/v5_6_ru.pt',BASE/'silero_service.py',BASE/'silero_voice.py'])
        missing=[str(p) for p in required if not p.is_file()]
        if missing:raise RuntimeError('Не найдены файлы:\n'+'\n'.join(missing))
    def start(self):
        if self.conversation and not self.conversation.finished.is_set():return
        try:
            backend=self.backend_key()
            if not self.demo:self.preflight(backend)
            self.persist()
            if self.settings_dialog and self.settings_dialog.window.winfo_exists():self.settings_dialog.stop_preview()
            self.conversation=Conversation(self.events,self.history,self.demo)
            self.mic_peak=0;self.mic_level_time=0.
            self.dialogue_deadline=None;self.dialogue_enabled=self.audio_settings['short_dialogue']
            self.clear_text(self.chat);self.add_text(self.chat,'Система','Запускаю '+ENGINES[backend][0]+'. Сначала прогрев и новое приветствие от Миты, затем разговор. Это может занять несколько минут.')
            self.ready=False;self.set_active(True);self.status.set('Запускаю разговор');self.tabs.select(self.chat_tab)
            self.conversation.start(backend,self.microphone.get(),True,**self.audio_settings);self.refresh_history()
        except Exception as exc:self.report_error(str(exc));self.set_active(False)
    def set_active(self,active):
        self.start_button.configure(state='disabled' if active else 'normal')
        self.stop_button.configure(state='normal' if active else 'disabled')
        self.combo.configure(state='disabled' if active else 'readonly')
        self.mic.configure(state='disabled' if active else 'normal')
        if not active:self.ready=False;self.send_button.configure(state='disabled')
    def stop(self):
        if self.conversation and not self.conversation.finished.is_set():
            self.status.set('Завершаю разговор…');self.ready=False;self.send_button.configure(state='disabled');self.stop_button.configure(state='disabled');self.conversation.stop()
    def submit(self):
        text=self.entry.get().strip()
        if not text or not self.ready:return
        try:self.conversation.text(text);self.entry.delete(0,'end')
        except Exception as exc:self.report_error(str(exc))
    @staticmethod
    def clear_text(box):box.configure(state='normal');box.delete('1.0','end');box.configure(state='disabled')
    def add_text(self,box,name,text,time=None):
        box.configure(state='normal');tag=name if name in ('Ты','Мита') else 'error' if 'ошиб' in name.lower() else 'system'
        when=('  '+time[11:19]) if time else ''
        box.insert('end',name+when+'\n',tag);box.insert('end',text+'\n\n');box.see('end');box.configure(state='disabled')
    def log(self,text):
        self.log_lines.extend(str(text).splitlines());self.log_lines=self.log_lines[-5000:];self.render_log()
    def render_log(self):
        lines=self.log_lines
        if self.only_errors.get():lines=[s for s in lines if re.search(r'error|ошиб|traceback|exception|failed|не удалось',s,re.I)]
        self.log_box.configure(state='normal');self.log_box.delete('1.0','end');self.log_box.insert('end','\n'.join(lines));self.log_box.see('end');self.log_box.configure(state='disabled')
    def clear_log(self):self.log_lines=[];self.render_log()
    def report_error(self,text):
        logging.error(text)
        self.errors+=1;self.error_count.set('Ошибок: '+str(self.errors));self.log('[Ошибка] '+text);self.add_text(self.chat,'Ошибка',text)
    def poll(self):
        try:
            for _ in range(200):
                event=self.events.get_nowait();kind=event.get('type')
                if kind=='message':self.add_text(self.chat,event.get('name','Система'),event.get('text',''),event.get('time'));self.refresh_history()
                elif kind=='status':self.status.set(event.get('text',''))
                elif kind=='ready':
                    if self.conversation and not self.conversation.stop_event.is_set():self.ready=True;self.send_button.configure(state='normal');self.status.set('Слушаю микрофон' if self.microphone.get() else 'Ожидаю сообщение');self.entry.focus_set()
                elif kind=='log':self.log(event.get('text',''))
                elif kind=='error':self.report_error(event.get('text','Ошибка'))
                elif kind=='memory_status':self.memory_panel.update_status(event.get('data',{}))
                elif kind=='event_state':self.event_panel.update_state(event.get('data',{}))
                elif kind=='warmup':self.log('[Прогрев завершён] '+json.dumps(event.get('data',{}),ensure_ascii=False))
                elif kind=='settings_applied':self.log('[Настройки речи применены] '+json.dumps(event.get('data',{}),ensure_ascii=False))
                elif kind=='mic_level':self.mic_peak=int(event.get('peak',0));self.mic_level_time=time.monotonic()
                elif kind=='dialogue_state':
                    data=event.get('data',{});self.dialogue_enabled=bool(data.get('enabled'));self.dialogue_deadline=data.get('deadline')
                elif kind=='turn_metrics':
                    data=event.get('data',{})
                    if data.get('status')!='ignored':self.turn_time.set(format_turn_summary(data))
                    self.log('Цикл: '+json.dumps(data,ensure_ascii=False))
                elif kind=='action_result':self.log('[Действие] '+json.dumps(event.get('data',{}),ensure_ascii=False))
                elif kind=='timings':
                    data=event.get('data',{});total=data.get('total_seconds',data.get('total'))
                    if total is not None:self.last_time.set(f'{total:.1f} с')
                    self.log('[Время озвучки] '+json.dumps(data,ensure_ascii=False))
                elif kind=='finished':self.set_active(False);self.status.set('Разговор завершён');self.refresh_history();self.event_panel.update_state({})
        except queue.Empty:pass
        self.update_dialogue_timer()
        if self.closing and (self.conversation is None or self.conversation.finished.is_set()):self.root.destroy();return
        self.root.after(100,self.poll)

    def update_dialogue_timer(self):
        from dialogue_timer import timer_text
        active=self.conversation is not None and not self.conversation.finished.is_set() and not self.conversation.stop_event.is_set()
        text,opened=timer_text(active,self.microphone.get(),self.ready,self.dialogue_enabled,self.dialogue_deadline,self.status.get(),time.monotonic())
        self.dialogue_timer.set(text);self.dialogue_label.configure(fg='#4dcc84' if opened else MUTED)
    def refresh_history(self):
        if not hasattr(self,'sessions'):return
        selected=self.selected_history
        for item in self.sessions.get_children():self.sessions.delete(item)
        for row in self.history.sessions():
            date=row['time'].replace('T',' ')[:19]
            self.sessions.insert('','end',iid=row['id'],values=(date,ENGINES.get(row['backend'],(row['backend'],''))[0]+' · '+str(row['count'])))
        if selected and self.sessions.exists(selected):self.sessions.selection_set(selected)
    def choose_history(self,event=None):
        selected=self.sessions.selection()
        if not selected:return
        self.selected_history=selected[0];self.clear_text(self.history_text)
        try:
            rows,bad=self.history.read(self.selected_history)
            for row in rows:
                if row.get('type')=='message':self.add_text(self.history_text,row.get('name','Система'),row.get('text',''),row.get('time'))
                elif row.get('type')=='error':self.add_text(self.history_text,'Ошибка',row.get('text',''),row.get('time'))
            if bad:self.add_text(self.history_text,'Система',f'Не удалось прочитать строк: {bad}. Остальные сообщения доступны.')
        except Exception as exc:self.report_error('История: '+str(exc))
    def export_history(self):
        if not self.selected_history:self.tabs.select(self.history_tab);return
        path=filedialog.asksaveasfilename(parent=self.root,title='Сохранить разговор',defaultextension='.txt',filetypes=[('Текст','*.txt')],initialfile='Мита_'+self.selected_history[:8]+'.txt')
        if path:
            try:
                from pathlib import Path
                Path(path).write_text(self.history_text.get('1.0','end'),encoding='utf-8')
            except OSError as exc:self.report_error('Экспорт: '+str(exc))
    def open_folder(self,path):
        try:path.mkdir(exist_ok=True);os.startfile(str(path))
        except OSError as exc:self.report_error(str(exc))
    def diagnostics(self):
        self.tabs.select(self.log_tab)
        def check():
            try:
                from launch_mita import status
                lines=['[Диагностика] '+str(BASE),f'Свободно на диске: {shutil.disk_usage(BASE).free/1024**3:.1f} GB']
                for key,value in ENGINES.items():
                    try:self.preflight(key);lines.append(value[0]+': файлы на месте')
                    except Exception as exc:lines.append(value[0]+': '+str(exc))
                lines.append('Ollama: '+('доступна' if status() is not None else 'не запущена; запустится при начале разговора'))
                self.events.put(dict(type='log',text='\n'.join(lines)))
            except Exception as exc:self.events.put(dict(type='error',text=str(exc)))
        threading.Thread(target=check,daemon=True).start()
    def close(self):
        self.event_panel.close()
        self.action_panel.close()
        if self.settings_dialog and self.settings_dialog.window.winfo_exists():self.settings_dialog.close()
        self.closing=True;self.stop()
        if self.conversation is None or self.conversation.finished.is_set():self.root.destroy()

def main():
    p=argparse.ArgumentParser();p.add_argument('--demo',action='store_true');args=p.parse_args()
    (BASE/'logs').mkdir(exist_ok=True)
    logging.basicConfig(filename=BASE/'logs/launcher.log',encoding='utf-8',level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    root=tk.Tk();app=Launcher(root,demo=args.demo)
    def exception(kind,value,tb):
        app.report_error(str(value));app.log(''.join(traceback.format_exception(kind,value,tb)))
    root.report_callback_exception=exception;root.mainloop()

if __name__=='__main__':main()
