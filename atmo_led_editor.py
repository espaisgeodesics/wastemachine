"""Nonmodal RGB USB settings; never changes the card's sound or visual."""
import tkinter as tk
from tkinter import ttk,messagebox
from atmo_led_rgb import LedConfig,serial_ports
from atmo_ui import scrollable_form

class LedEditor(ttk.Frame):
    def __init__(self,window,app):
        super().__init__(window,padding=14);self.pack(fill='both',expand=True)
        self.app=app;self.window=window;self.generation=app.led_project_generation;self.timer=None
        cfg=app.led_rgb.config
        self.enabled=tk.BooleanVar(value=cfg.enabled);self.port=tk.StringVar(value=cfg.port)
        self.card=tk.StringVar(value=f'{cfg.card+1:02d}');self.fade=tk.StringVar(value=str(cfg.fade_out_s));self.status=tk.StringVar()
        footer=ttk.Frame(self);footer.pack(side='bottom',fill='x',pady=(8,0))
        ttk.Button(footer,text='APLICAR AJUSTOS',command=self.apply).pack(fill='x',pady=3)
        ttk.Button(footer,text='APLICAR I CONNECTAR USB',command=self.connect,style='Accent.TButton').pack(fill='x',pady=3)
        body=scrollable_form(self,padding=0)
        ttk.Label(body,text='LED RGB · Arduino USB',font=('Segoe UI',15,'bold')).pack(anchor='w',pady=(0,10))
        ttk.Label(body,text='Segueix el Cercle cromàtic 360° de la targeta. X/Y trien color; intensitat màxima fixa. No canvia la funció musical ni el visual.',wraplength=470).pack(fill='x',pady=5)
        ttk.Checkbutton(body,text='Activar el seguiment del color de la targeta',variable=self.enabled).pack(anchor='w',pady=8)
        ttk.Label(body,text='Targeta que controla aquest LED (01–16)').pack(anchor='w')
        ttk.Combobox(body,textvariable=self.card,values=[f'{i+1:02d}' for i in range(16)],state='readonly').pack(fill='x',pady=4)
        ttk.Label(body,text='Port USB de l’UNO (el teu era COM3)').pack(anchor='w',pady=(10,0))
        self.ports=ttk.Combobox(body,textvariable=self.port);self.ports.pack(fill='x',pady=4)
        ttk.Button(body,text='ACTUALITZAR PORTS USB',command=self.refresh).pack(fill='x',pady=3)
        ttk.Label(body,text='Apagada suau en retirar la targeta (segons)').pack(anchor='w',pady=(10,0))
        ttk.Spinbox(body,textvariable=self.fade,from_=0,to=60,increment=.5,width=8).pack(anchor='w',pady=4)
        ttk.Label(body,text='Tanca el Monitor serie d’Arduino IDE abans de connectar. Velocitat fixa: 115200. L’UNO pot trigar uns 2 segons a iniciar-se.',wraplength=470).pack(fill='x',pady=10)
        row=ttk.Frame(body);row.pack(fill='x',pady=4)
        for name,rgb in [('VERMELL',(255,0,0)),('VERD',(0,255,0)),('BLAU',(0,0,255)),('APAGAR',(0,0,0))]:
            ttk.Button(row,text=name,command=lambda value=rgb:self.test(value)).pack(side='left',expand=True,fill='x',padx=2)
        ttk.Label(body,text='Les proves duren 3 segons i després torna el control de la targeta.',wraplength=470).pack(fill='x',pady=4)
        ttk.Button(body,text='DESCONNECTAR I APAGAR',command=self.disconnect).pack(fill='x',pady=6)
        ttk.Label(body,textvariable=self.status,wraplength=470).pack(fill='x',pady=8)
        ttk.Label(body,text='Prem APLICAR i desa el projecte d’ATMO per conservar aquests ajustos. En obrir-lo hauràs de connectar explícitament l’USB. No és una sortida DMX ni alimenta tires de LED.',wraplength=470).pack(fill='x',pady=8)
        self.refresh();self.poll();window.bind('<Destroy>',self.destroyed,add='+')
    def refresh(self):
        try:self.ports['values']=[port for port,description in serial_ports()]
        except Exception as exc:self.status.set('No s’han pogut llegir els ports USB: '+str(exc))
    def apply(self):
        try:
            if self.generation!=self.app.led_project_generation:raise ValueError('El projecte ha canviat. Torna a obrir els ajustos LED.')
            cfg=LedConfig.parse(dict(enabled=self.enabled.get(),port=self.port.get().strip(),card=int(self.card.get())-1,fade_out_s=float(self.fade.get().replace(',','.'))))
            card=self.app.cards[cfg.card]
            if cfg.enabled and (card.get('visual')!=12 or card.get('function') in ('Cap acció','Activar zona espacial')):
                raise ValueError('Assigna primer el visual «Cercle cromàtic 360°» a aquesta targeta, conserva la funció que utilitzes i prem APLICAR / CREAR TARGETA.')
            self.app.led_rgb.configure(cfg.to_dict());self.app.status.set('Ajustos LED aplicats. Desa el projecte d’ATMO.');return True
        except (ValueError,tk.TclError) as exc:messagebox.showerror('LED RGB USB',str(exc),parent=self.window);return False
    def connect(self):
        if self.apply():
            try:self.app.led_rgb.connect()
            except ValueError as exc:messagebox.showerror('LED RGB USB',str(exc),parent=self.window)
    def disconnect(self):
        if not self.app.led_rgb.disconnect():messagebox.showwarning('LED RGB USB','El port encara s’està tancant. Espera abans de reconnectar.',parent=self.window)
    def test(self,rgb):
        try:
            if self.app.muted:raise ValueError('Desactiva SILENCI ABSOLUT abans de provar els colors.')
            self.app.led_rgb.test(rgb)
        except ValueError as exc:messagebox.showerror('LED RGB USB',str(exc),parent=self.window)
    def poll(self):
        worker=self.app.led_rgb.worker
        if worker is None:text='USB desconnectat · '+self.app.led_rgb.config.port
        else:
            info=worker.snapshot();labels={'connecting':'Inicialitzant UNO…','ready':'Connectat','error':'Error USB','disconnected':'Desconnectat'}
            text=f'{labels[info["state"]]} · {info["port"]} · RGB {info["rgb"]} · {info["sent"]} ordres'
            if info['error']:text+=' · '+info['error']+' · Tanca el Monitor serie i comprova COM/USB.'
        if self.generation!=self.app.led_project_generation:text+=' · Projecte canviat: torna a obrir aquesta finestra.'
        self.status.set(text);self.timer=self.after(200,self.poll)
    def destroyed(self,event):
        if event.widget is self.window and self.timer is not None:
            try:self.after_cancel(self.timer)
            except tk.TclError:pass
            self.timer=None
