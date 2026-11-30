"""Launcher view/editor for durable facts and persona; no model loading."""
import tkinter as tk
from tkinter import ttk,scrolledtext
from mita_memory import MemoryStore

BG='#0f111a';PANEL='#191d2b';TEXT='#e9edf7';MUTED='#9da7be';ACCENT='#edabc3';FIELD='#121622'
TOPICS={'name':'Имя','favorite_music':'Любимая музыка','favorite_food':'Любимая еда','favorite_color':'Любимый цвет','occupation':'Занятие','hobbies':'Увлечения','hobby':'Увлечение','likes':'Нравится','dislikes':'Не нравится','communication_style':'Манера общения'}
SOURCES={'manual':'Правка в лаунчере','user_statement':'Твоя реплика','character_choice':'Выбор Миты (образ)','character_user':'Ты задал образ'}

class MemoryPanel:
    def __init__(self,app,parent,path=None):
        self.app=app;self.parent=parent;self.store=MemoryStore(path)
        self.status=tk.StringVar(value='SQLite доступна. Chroma проверится при начале разговора.')
        self.stats=tk.StringVar();self.scene=tk.StringVar();self.rows={}
        self.label=tk.Label(parent,textvariable=self.status,bg=BG,fg=MUTED,font=('Segoe UI',10),anchor='w',wraplength=650,justify='left')
        self.label.pack(fill='x',pady=(14,4))
        tk.Label(parent,textvariable=self.stats,bg=BG,fg=ACCENT,font=('Segoe UI',10),anchor='w').pack(fill='x',pady=(0,10))
        tk.Label(parent,textvariable=self.scene,bg=BG,fg=MUTED,font=('Segoe UI',10),anchor='w',wraplength=650,justify='left').pack(fill='x',pady=(0,10))
        bar=tk.Frame(parent,bg=BG);bar.pack(fill='x',pady=(0,10))
        for text,callback in [('Новый факт',self.new),('Изменить',self.edit),('Забыть',self.forget),('Обновить',self.refresh)]:app.button(bar,text,callback).pack(side='left',padx=(0,6))
        app.button(bar,'Образ Миты',self.persona_editor).pack(side='right')
        self.tree=ttk.Treeview(parent,columns=('who','topic','value','source'),show='headings',height=7,selectmode='browse')
        for name,title,width in [('who','О ком',95),('topic','О чём',135),('value','Сведение',280),('source','Источник',145)]:
            self.tree.heading(name,text=title);self.tree.column(name,width=width)
        self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.selected);self.tree.bind('<Double-1>',lambda e:self.edit())
        self.details=app.text_box(parent);self.details.configure(height=7,font=('Segoe UI',10));self.details.pack(fill='x',pady=(10,8))
        foot=tk.Frame(parent,bg=BG);foot.pack(fill='x')
        tk.Label(foot,text='Забытый факт исключается из памяти. Архив диалогов сохраняется.',bg=BG,fg=MUTED,font=('Segoe UI',9),wraplength=300,justify='left').pack(side='left')
        app.button(foot,'Архив диалогов',self.archive).pack(side='right')
        app.button(foot,'Обзор событий',self.overview).pack(side='right',padx=(0,6))
        self.refresh()
    def refresh(self):
        try:
            selected=self.tree.selection();self.rows={r['id']:r for r in self.store.facts()}
            for id in self.tree.get_children():self.tree.delete(id)
            for id,row in self.rows.items():
                self.tree.insert('','end',iid=id,values=('Ты' if row['subject']=='user' else 'Мита • образ',TOPICS.get(row['topic'],row['topic'].replace('_',' ')),row['value'],SOURCES.get(row['source_kind'],row['source_kind'])))
            if selected and selected[0] in self.rows:self.tree.selection_set(selected[0])
            stats=self.store.stats();self.stats.set(f"Постоянных фактов: {stats['facts']}   ·   Диалогов в архиве: {stats['episodes']}   ·   Обзоров: {stats['summaries']}")
            scene=self.store.character_scene();self.scene.set('Образ на '+scene['date']+': '+scene['outfit']+' (условная сцена, не постоянный вкус).')
        except Exception as exc:self.app.report_error('Память: '+str(exc))
    def update_status(self,data):
        if data.get('chroma_ok'):
            self.status.set('Память работает: постоянные факты SQLite + смысловой поиск Chroma.');self.label.configure(fg=ACCENT)
        else:
            self.status.set('Chroma недоступна. SQLite сохраняет факты и архив; подробности в журнале.');self.label.configure(fg='#ff9fae')
        self.refresh()
    def selected(self,event=None):
        selection=self.tree.selection()
        if not selection:return
        row=self.rows.get(selection[0])
        if not row:return
        self.app.clear_text(self.details)
        self.app.add_text(self.details,'Сведение',row['value'])
        self.app.add_text(self.details,'Источник',SOURCES.get(row['source_kind'],row['source_kind'])+'\n'+(row['evidence'] or 'Задано через редактор.'))
        self.app.add_text(self.details,'Даты','Создано: '+row['created_at']+'\nОбновлено: '+row['updated_at'])
    def new(self):self.editor()
    def edit(self):
        selected=self.tree.selection()
        if selected:self.editor(self.rows.get(selected[0]))
    def editor(self,row=None):
        window=tk.Toplevel(self.app.root);window.title('Исправить факт' if row else 'Новый факт');window.geometry('580x390');window.minsize(520,360);window.configure(bg=BG);window.transient(self.app.root)
        body=tk.Frame(window,bg=BG);body.pack(fill='both',expand=True,padx=20,pady=16)
        tk.Label(body,text='О ком',bg=BG,fg=MUTED).pack(anchor='w')
        subject=tk.StringVar(value='О тебе' if not row or row['subject']=='user' else 'О Мите (образ)')
        who=ttk.Combobox(body,textvariable=subject,values=['О тебе','О Мите (образ)'],state='disabled' if row else 'readonly');who.pack(fill='x',pady=(4,12))
        tk.Label(body,text='О чём это сведение',bg=BG,fg=MUTED).pack(anchor='w')
        topic=tk.Entry(body,bg=PANEL,fg=TEXT,insertbackground=TEXT,relief='flat',font=('Segoe UI',11));topic.pack(fill='x',ipady=7,pady=(4,12))
        if row:topic.insert(0,TOPICS.get(row['topic'],row['topic']));topic.configure(state='readonly',readonlybackground=PANEL)
        tk.Label(body,text='Что Мита должна помнить',bg=BG,fg=MUTED).pack(anchor='w')
        value=tk.Text(body,height=4,bg=PANEL,fg=TEXT,insertbackground=TEXT,relief='flat',font=('Segoe UI',11),wrap='word');value.pack(fill='both',expand=True,pady=(4,12))
        if row:value.insert('1.0',row['value'])
        def save():
            try:
                key=row['topic'] if row else next((k for k,v in TOPICS.items() if v.lower()==topic.get().strip().lower()),topic.get())
                self.store.put_fact('user' if subject.get()=='О тебе' else 'mita',key,value.get('1.0','end').strip(),'manual','Задано пользователем через редактор памяти.')
                self.refresh();window.destroy()
            except Exception as exc:self.app.report_error('Не удалось сохранить факт: '+str(exc))
        self.app.button(body,'Сохранить',save,primary=True).pack(anchor='e')
    def forget(self):
        selected=self.tree.selection()
        if selected:
            try:
                self.store.forget(selected[0]);self.refresh();self.app.clear_text(self.details)
                self.app.add_text(self.details,'Система','Факт забыт. Прошлые версии не используются как действующие сведения.')
            except Exception as exc:self.app.report_error(str(exc))
    def persona_editor(self):
        profile=self.store.persona();window=tk.Toplevel(self.app.root);window.title('Образ Миты');window.geometry('700x590');window.minsize(580,500);window.configure(bg=BG);window.transient(self.app.root)
        body=tk.Frame(window,bg=BG);body.pack(fill='both',expand=True,padx=20,pady=18)
        tk.Label(body,text='Постоянная основа образа. Выбранные Митой вкусы хранятся отдельно.',bg=BG,fg=MUTED,wraplength=650,justify='left').pack(anchor='w',pady=(0,14))
        fields={}
        for key,title in [('character','Характер и манера общения'),('story','Основа истории')]:
            tk.Label(body,text=title,bg=BG,fg=ACCENT,font=('Segoe UI',11,'bold')).pack(anchor='w')
            box=tk.Text(body,bg=PANEL,fg=TEXT,insertbackground=TEXT,relief='flat',font=('Segoe UI',11),wrap='word',height=6);box.pack(fill='both',expand=True,pady=(6,14));box.insert('1.0',profile[key]);fields[key]=box
        def save():
            try:self.store.set_persona(fields['character'].get('1.0','end'),fields['story'].get('1.0','end'));window.destroy()
            except Exception as exc:self.app.report_error(str(exc))
        self.app.button(body,'Сохранить образ',save,primary=True).pack(anchor='e')
    def overview(self):
        window=tk.Toplevel(self.app.root);window.title('Обзор событий');window.geometry('850x620');window.configure(bg=BG);window.transient(self.app.root)
        tk.Label(window,text='Накопительная выборка твоих дословных реплик. Полная история — в архиве. Это цитаты, а не подтверждённые факты или пересказ нейросети.',bg=BG,fg=MUTED,wraplength=800,justify='left').pack(fill='x',padx=16,pady=12)
        box=self.app.text_box(window);box.pack(fill='both',expand=True,padx=16,pady=(0,16))
        from source_memory import outline_records
        summaries=self.store.summaries(8)
        if not summaries:self.app.add_text(box,'Система','Обзор появится после разговора. Память не требует загрузки дополнительной модели.')
        for summary in summaries:
            entries=outline_records(self.store,summary['session_id'])
            self.app.add_text(box,'Разговор '+summary['session_id'][:8], 'Обновлено: '+summary['updated_at'])
            if entries:
                for entry in entries:
                    self.app.add_text(box,entry['speaker']+' · '+(entry['time'] or 'Дата неизвестна'),entry['text']+(' [выдержка]' if entry['excerpt'] else '')+'\nИсточник: '+entry['episode_id'])
            else:self.app.add_text(box,'Предыдущая сводка',summary['text'])
    def archive(self):
        window=tk.Toplevel(self.app.root);window.title('Архив воспоминаний');window.geometry('900x650');window.configure(bg=BG);window.transient(self.app.root)
        tk.Label(window,text='Последние двести диалогов. Старые записи Chroma — архив с неизвестной исходной датой, а не подтверждённые факты.',bg=BG,fg=MUTED,wraplength=850,justify='left').pack(fill='x',padx=16,pady=12)
        tree=ttk.Treeview(window,columns=('date','source','text'),show='headings',height=7)
        for col,title,width in [('date','Дата',180),('source','Источник',160),('text','Начало разговора',500)]:tree.heading(col,text=title);tree.column(col,width=width)
        tree.pack(fill='x',padx=16);details=self.app.text_box(window);details.pack(fill='both',expand=True,padx=16,pady=12)
        rows={r['id']:r for r in self.store.episodes(200)}
        for id,r in rows.items():tree.insert('','end',iid=id,values=(r['occurred_at'] or 'Дата неизвестна','Старый архив Chroma' if r['source_kind']=='legacy' else 'Диалог',r['user_text'][:100]))
        def select(event=None):
            selected=tree.selection()
            if selected:
                row=rows[selected[0]];self.app.clear_text(details);self.app.add_text(details,'Ты',row['user_text']);self.app.add_text(details,'Мита',row['reply'])
        tree.bind('<<TreeviewSelect>>',select)
