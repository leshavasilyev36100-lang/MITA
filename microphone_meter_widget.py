import tkinter as tk
from audio_meter import peak_position,position_peak
BG='#0f111a';MUTED='#9da7be'

class MicLevelControl(tk.Frame):
    def __init__(self,parent,threshold):
        super().__init__(parent,bg=BG)
        self.threshold=threshold;self.peak=None;self.last_threshold=2000
        self.canvas=tk.Canvas(self,height=48,bg=BG,highlightthickness=0,cursor='hand2');self.canvas.pack(fill='x')
        self.caption=tk.StringVar(value='Нет измерения')
        self.label=tk.Label(self,textvariable=self.caption,bg=BG,fg=MUTED,font=('Segoe UI',10),anchor='w');self.label.pack(fill='x')
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<Button-1>',self.drag);self.canvas.bind('<B1-Motion>',self.drag)
        self.trace=self.threshold.trace_add('write',lambda *args:self.draw())
        self.bind('<Destroy>',self.destroyed)
    def destroyed(self,event):
        if event.widget is self:
            try:self.threshold.trace_remove('write',self.trace)
            except tk.TclError:pass
    def drag(self,event):
        width=max(1,self.canvas.winfo_width()-24)
        self.threshold.set(str(position_peak((event.x-12)/width)))
    def set_level(self,peak):self.peak=None if peak is None else max(0,int(peak));self.draw()
    def draw(self):
        try:
            value=int(self.threshold.get());valid=1<=value<=32767
        except (ValueError,tk.TclError):valid=False
        if valid:self.last_threshold=value
        c=self.canvas;width=max(1,c.winfo_width()-24);left=12;right=left+width;y=19
        marker=left+width*peak_position(self.last_threshold);c.delete('all')
        c.create_line(left,y,marker,y,fill='#6b552d',width=4,capstyle='round')
        c.create_line(marker,y,right,y,fill='#265c40',width=4,capstyle='round')
        if self.peak is not None and self.peak>0:
            end=left+width*peak_position(self.peak)
            c.create_line(left,y,min(end,marker),y,fill='#f4bc4b',width=8,capstyle='round')
            if end>marker:c.create_line(marker,y,end,y,fill='#4dcc84',width=8,capstyle='round')
        c.create_oval(marker-7,y-7,marker+7,y+7,fill='#f5f5fa',outline='#a3a9ba')
        c.create_text(left,40,text='Тихо',anchor='w',fill=MUTED,font=('Segoe UI',9))
        c.create_text(right,40,text='Громко',anchor='e',fill=MUTED,font=('Segoe UI',9))
        if not valid:text='Введите порог от 1 до 32767';color='#ff9fae'
        elif self.peak is None:text='Нет измерения';color=MUTED
        elif self.peak>=32000:text='Сигнал близок к перегрузке';color='#ff9fae'
        elif self.peak>self.last_threshold:text='Выше выбранного порога';color='#4dcc84'
        else:text='Ниже выбранного порога';color='#f4bc4b'
        self.caption.set(text);self.label.configure(fg=color)
