"""Registered desktop targets and durable action results in the launcher."""
import time,tkinter as tk
from tkinter import ttk,filedialog,simpledialog
from mita_actions import ActionStore
BG='#0f111a';PANEL='#191d2b';TEXT='#e9edf7';MUTED='#9da7be';ACCENT='#edabc3'
class ActionPanel:
    def __init__(self,app,parent,path=None):
        self.app=app;self.parent=parent;self.store=None;self.closed=False;self.timer=None;self.signature=None
        self.feedback=tk.StringVar();self.enabled=tk.BooleanVar();self.speak=tk.BooleanVar()
        try:self.store=ActionStore(path)
        except Exception as exc:self.feedback.set(str(exc))
        tk.Label(parent,text='Действия на компьютере',bg=BG,fg=ACCENT,font=('Segoe UI',13,'bold')).pack(anchor='w',pady=(14,6))
        for label,var,key in [('Разрешить действия по моим командам',self.enabled,'enabled'),('Озвучивать результаты (действие выполняется до озвучки)',self.speak,'speak')]:
            tk.Checkbutton(parent,text=label,variable=var,command=lambda k=key,v=var:self.configure(k,v.get()),bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,anchor='w').pack(fill='x')
        tk.Label(parent,text='«Мита, открой калькулятор», «открой папку проект», «громкость сорок процентов», «поставь музыку на паузу». Только зарегистрированные программы и папки; ссылки — http/https.',bg=BG,fg=MUTED,wraplength=580,justify='left').pack(fill='x',pady=(6,10))
        self.targets=ttk.Treeview(parent,columns=('kind','target'),show='tree headings',height=5,selectmode='browse')
        self.targets.heading('#0',text='Название команды');self.targets.column('#0',width=160)
        self.targets.heading('kind',text='Тип');self.targets.column('kind',width=80)
        self.targets.heading('target',text='Что открыть');self.targets.column('target',width=300)
        self.targets.pack(fill='both',expand=True)
        bar=tk.Frame(parent,bg=BG);bar.pack(fill='x',pady=8)
        for label,kind in [('Программа','app'),('Папка','folder'),('Сайт','site')]:app.button(bar,'+ '+label,lambda k=kind:self.add(k)).pack(side='left',padx=(0,5))
        app.button(bar,'Убрать название',self.remove).pack(side='right')
        tk.Label(parent,text='Последние действия',bg=BG,fg=TEXT).pack(anchor='w',pady=(4,6))
        self.history=ttk.Treeview(parent,columns=('time','status','message'),show='headings',height=5)
        for key,title,width in [('time','Когда',135),('status','Результат',110),('message','Подробности',350)]:self.history.heading(key,text=title);self.history.column(key,width=width)
        self.history.pack(fill='both',expand=True)
        self.history.bind('<<TreeviewSelect>>',self.detail)
        tk.Label(parent,textvariable=self.feedback,bg=BG,fg=ACCENT,wraplength=580,justify='left').pack(fill='x',pady=8)
        self.refresh()
    def configure(self,key,value):
        try:self.store.configure(key,value)
        except Exception as exc:self.feedback.set(str(exc))
    def add(self,kind):
        if kind=='app':target=filedialog.askopenfilename(parent=self.parent,title='Выбрать программу',filetypes=[('Программа','*.exe')])
        elif kind=='folder':target=filedialog.askdirectory(parent=self.parent,title='Выбрать папку')
        else:target=simpledialog.askstring('Адрес сайта','Ссылка http:// или https://',parent=self.parent)
        if not target:return
        alias=simpledialog.askstring('Название команды','Как Мита должна называть этот объект?',parent=self.parent)
        if not alias:return
        try:self.store.add(alias,kind,target);self.signature=None;self.feedback.set('Название добавлено. Теперь можно попросить его открыть.')
        except Exception as exc:self.feedback.set(str(exc))
    def remove(self):
        selection=self.targets.selection()
        if not selection:return
        try:self.store.remove(selection[0]);self.signature=None;self.feedback.set('Убрано только название команды. Сам файл или папка не удалены.')
        except Exception as exc:self.feedback.set(str(exc))
    def detail(self,event=None):
        selection=self.history.selection()
        if selection:self.feedback.set(self.history.item(selection[0],'values')[-1])
    def refresh(self):
        if self.closed:return
        try:
            if self.store:
                settings=self.store.settings();self.enabled.set(settings['enabled']);self.speak.set(settings['speak'])
                targets=self.store.targets();history=self.store.recent();signature=(str(targets),str(history))
                if signature!=self.signature:
                    for tree in (self.targets,self.history):
                        for item in tree.get_children():tree.delete(item)
                    for row in targets:self.targets.insert('','end',iid=row['alias'],text=row['alias'],values=({'app':'Программа','folder':'Папка','site':'Сайт'}[row['kind']],row['target']))
                    labels={'verified':'Проверено','accepted':'Принято плеером','dispatched':'Передано Windows','failed':'Не выполнено','unknown':'Результат неизвестен','started':'Начато, результат неизвестен'}
                    for row in history:self.history.insert('','end',iid=row['id'],values=(time.strftime('%d.%m %H:%M:%S',time.localtime(row['at'])),labels.get(row['status'],row['status']),row['message']))
                    self.signature=signature
        except Exception as exc:self.feedback.set(str(exc))
        self.timer=self.parent.after(1000,self.refresh)
    def close(self):
        self.closed=True
        if self.timer:
            try:self.parent.after_cancel(self.timer)
            except tk.TclError:pass
