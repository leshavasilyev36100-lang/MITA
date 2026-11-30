"""Launcher view for current event state and durable requested reminders."""
import time
import tkinter as tk
from tkinter import ttk
from mita_events import EventStore

BG='#0f111a';PANEL='#191d2b';TEXT='#e9edf7';MUTED='#9da7be';ACCENT='#edabc3'
STATUS={'pending':'Ожидает','delivering':'Готовится / звучит','delivered':'Доставлено','cancelled':'Отменено','missed':'Пропущено','failed':'Ошибка озвучки'}

class EventPanel:
    def __init__(self,app,parent,path=None):
        self.app=app;self.parent=parent;self.store=None;self._timer=None;self._closed=False;self._signature=None
        self.state=tk.StringVar(value='Нет активного разговора.');self.feedback=tk.StringVar();self.voice=tk.BooleanVar(value=True)
        try:self.store=EventStore(path);self.voice.set(self.store.voice_enabled())
        except Exception as exc:self.feedback.set('События недоступны: '+str(exc))
        tk.Label(parent,text='Напоминания и события',bg=BG,fg=ACCENT,font=('Segoe UI',13,'bold'),anchor='w').pack(fill='x',pady=(16,8))
        tk.Label(parent,textvariable=self.state,bg=BG,fg=MUTED,anchor='w',wraplength=570,justify='left').pack(fill='x',pady=(0,12))
        tk.Label(parent,text='Что напомнить',bg=BG,fg=TEXT,anchor='w').pack(fill='x')
        self.text=tk.Entry(parent,bg=PANEL,fg=TEXT,insertbackground=TEXT,font=('Segoe UI',11),relief='flat');self.text.pack(fill='x',ipady=9,pady=(5,10))
        row=tk.Frame(parent,bg=BG);row.pack(fill='x')
        tk.Label(row,text='Через',bg=BG,fg=MUTED).pack(side='left')
        self.minutes=tk.StringVar(value='10')
        ttk.Spinbox(row,from_=1,to=10080,width=7,textvariable=self.minutes).pack(side='left',padx=8)
        tk.Label(row,text='минут',bg=BG,fg=MUTED).pack(side='left')
        app.button(row,'Добавить',self.add).pack(side='right')
        tk.Checkbutton(parent,text='Озвучивать напоминания голосом Миты',variable=self.voice,command=self.set_voice,bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,activeforeground=TEXT,anchor='w').pack(fill='x',pady=(12,5))
        tk.Label(parent,text='Срабатывают при запущенном разговоре, после паузы и окончания короткого диалога. Без озвучки появятся текстом. Опоздавшие больше чем на 15 минут отмечаются как пропущенные.',bg=BG,fg=MUTED,wraplength=570,justify='left',anchor='w').pack(fill='x',pady=(0,8))
        from mita_initiative import InitiativeStore
        self.initiative_store=None
        try:self.initiative_store=InitiativeStore(path)
        except Exception as exc:self.feedback.set('Инициатива недоступна: '+str(exc))
        self.initiative_enabled=tk.BooleanVar(value=self.initiative_store.settings()['enabled'] if self.initiative_store else False)
        tk.Checkbutton(parent,text='Мита может сама возвращаться к прошлым темам',variable=self.initiative_enabled,command=self.set_initiative,bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,activeforeground=TEXT,anchor='w').pack(fill='x',pady=(6,2))
        quiet=tk.Frame(parent,bg=BG);quiet.pack(fill='x',pady=(0,6))
        app.button(quiet,'Тишина на час',self.pause_initiative).pack(side='left')
        app.button(quiet,'Разрешить инициативу',self.resume_initiative).pack(side='left',padx=8)
        self.initiative_status=tk.StringVar()
        tk.Label(parent,textvariable=self.initiative_status,bg=BG,fg=MUTED,wraplength=570,justify='left',anchor='w').pack(fill='x',pady=(0,5))
        footer=tk.Frame(parent,bg=BG);footer.pack(side='bottom',fill='x')
        self.tree=ttk.Treeview(parent,columns=('due','state','task'),show='headings',height=4,selectmode='browse')
        for name,title,width in [('due','Когда',145),('state','Состояние',145),('task','Напоминание',300)]:
            self.tree.heading(name,text=title);self.tree.column(name,width=width,minwidth=80)
        self.tree.pack(fill='both',expand=True)
        bar=tk.Frame(footer,bg=BG);bar.pack(fill='x',pady=(8,4))
        app.button(bar,'Отменить выбранное',self.cancel).pack(side='left')
        tk.Label(footer,textvariable=self.feedback,bg=BG,fg=ACCENT,anchor='w',wraplength=570,justify='left').pack(fill='x',pady=(4,8))
        self.refresh()

    def set_initiative(self):
        try:self.initiative_store.configure(enabled=self.initiative_enabled.get())
        except Exception as exc:self.feedback.set(str(exc))

    def pause_initiative(self):
        try:self.initiative_store.configure(quiet_until=time.time()+3600)
        except Exception as exc:self.feedback.set(str(exc))

    def resume_initiative(self):
        try:self.initiative_store.configure(enabled=True,quiet_until=0)
        except Exception as exc:self.feedback.set(str(exc))

    def update_state(self,states):
        stage=states.get('conversation',{}).get('stage')
        self.state.set('Сейчас: '+stage if stage else 'Нет активного разговора.')

    def add(self):
        try:
            if self.store is None:raise RuntimeError('Хранилище событий недоступно')
            value=float(self.minutes.get().replace(',','.'))
            self.store.schedule(self.text.get(),value*60)
            self.text.delete(0,'end');self._signature=None;self.feedback.set('Сохранено. Для доставки разговор должен быть запущен.')
        except Exception as exc:self.feedback.set(str(exc))

    def cancel(self):
        selected=self.tree.selection()
        if not selected or self.store is None:return
        try:
            changed=self.store.cancel(selected[0]);self._signature=None
            self.feedback.set('Отменено. Уже начавшуюся озвучку это не прерывает.' if changed else 'Это напоминание уже завершено.')
        except Exception as exc:self.feedback.set(str(exc))

    def set_voice(self):
        try:
            if self.store is None:raise RuntimeError('Хранилище событий недоступно')
            self.store.set_voice(self.voice.get());self.feedback.set('Озвучка включена.' if self.voice.get() else 'Напоминания будут только текстом.')
        except Exception as exc:self.feedback.set(str(exc))

    def refresh(self):
        if self._closed:return
        try:
            if self.initiative_store:
                settings=self.initiative_store.settings()
                self.initiative_enabled.set(settings['enabled'])
                status='Инициатива выключена.' if not settings['enabled'] else ('Тихий режим до '+time.strftime('%d.%m %H:%M',time.localtime(settings['quiet_until'])) if settings['quiet_until']>time.time() else 'Инициатива включена: до двух обращений в день, не чаще раза в час.')
                self.initiative_status.set(status)
            if self.store is not None:
                rows=self.store.list();now=time.time()
                values=[(r['id'],time.strftime('%d.%m %H:%M:%S',time.localtime(r['due'])),
                         'Пора — ждёт паузы' if r['status']=='pending' and r['due']<=now else STATUS.get(r['status'],r['status']),r['text']) for r in rows]
                signature=tuple(values)
                if signature!=self._signature:
                    selected=self.tree.selection()
                    for id in self.tree.get_children():self.tree.delete(id)
                    for id,due,status,text in values:self.tree.insert('','end',iid=id,values=(due,status,text))
                    if selected and self.tree.exists(selected[0]):self.tree.selection_set(selected[0])
                    self._signature=signature
        except Exception as exc:self.feedback.set('Не удалось обновить список: '+str(exc))
        self._timer=self.parent.after(1000,self.refresh)

    def close(self):
        self._closed=True
        if self._timer is not None:
            try:self.parent.after_cancel(self._timer)
            except tk.TclError:pass
