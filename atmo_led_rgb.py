"""Optional Arduino RGB output. Single serial owner; bounded latest-color mailbox."""
from dataclasses import dataclass,asdict
import colorsys,math,threading,time

@dataclass(frozen=True)
class LedConfig:
    enabled:bool=False
    port:str='COM3'
    card:int=0
    fade_out_s:float=2.
    @classmethod
    def parse(cls,data=None):
        if data is None:data={}
        if not isinstance(data,dict) or set(data)-{'enabled','port','card','fade_out_s'}:raise ValueError('Configuració LED RGB no vàlida')
        cfg=cls(**data)
        if type(cfg.enabled) is not bool:raise ValueError('LED activat: valor no vàlid')
        if not isinstance(cfg.port,str) or not cfg.port.strip() or len(cfg.port)>128 or any(ord(c)<32 for c in cfg.port):raise ValueError('Indica un port USB vàlid, per exemple COM3')
        if type(cfg.card) is not int or not 0<=cfg.card<16:raise ValueError('Targeta LED: 1–16')
        if isinstance(cfg.fade_out_s,bool) or not isinstance(cfg.fade_out_s,(float,int)) or not math.isfinite(cfg.fade_out_s) or not 0<=cfg.fade_out_s<=60:raise ValueError('Apagada LED: 0–60 segons')
        return cfg
    def to_dict(self):return asdict(self)


def wheel_rgb(x,y):
    """Same hue/saturation as Cercle cromàtic 360°, with fixed full brightness."""
    dx=(max(0.,min(1.,x))-.5)*2;dy=(.5-max(0.,min(1.,y)))*2
    degrees=(math.degrees(math.atan2(dy,dx))+360)%360
    hue=(int(degrees/2)%180)/180
    return tuple(round(v*255) for v in colorsys.hsv_to_rgb(hue,240/255,1.))


def rgb_message(rgb):
    if len(rgb)!=3 or any(type(v) is not int or not 0<=v<=255 for v in rgb):raise ValueError('RGB: tres enters de 0 a 255')
    return ('%d %d %d\n'%tuple(rgb)).encode('ascii')


def serial_ports():
    from serial.tools import list_ports
    return tuple((p.device,p.description) for p in list_ports.comports())


def open_serial(port):
    import serial
    return serial.Serial(port=port,baudrate=115200,timeout=0,write_timeout=.2)


class SerialRGB:
    def __init__(self,port,factory=open_serial,boot_s=2.,period=1/30):
        self.port=port;self.factory=factory;self.boot_s=boot_s;self.period=period
        self.lock=threading.Lock();self.stop=threading.Event();self.thread=None
        self.desired=(0,0,0);self.state='disconnected';self.error='';self.sent=0;self.last_sent=None
    def start(self):
        if self.thread is None:
            self.state='connecting';self.thread=threading.Thread(target=self.run,name='atmo-led-usb',daemon=True);self.thread.start()
        return self
    @property
    def is_running(self):return self.thread is not None and self.thread.is_alive()
    def set_rgb(self,rgb):
        rgb_message(rgb)
        with self.lock:self.desired=tuple(rgb)
    def snapshot(self):
        with self.lock:return dict(state=self.state,error=self.error,sent=self.sent,port=self.port,rgb=self.desired,last_rgb=self.last_sent)
    def close(self,timeout=.5):
        self.stop.set()
        if self.thread is not None:self.thread.join(timeout)
        return not self.is_running
    def run(self):
        handle=None;failure=''
        try:
            handle=self.factory(self.port)
            # Opening an UNO resets it. Wait off the Tk/audio thread, then send
            # the newest requested color, never a backlog of positions.
            if self.stop.wait(self.boot_s):return
            last=None;last_at=0.
            while not self.stop.is_set():
                with self.lock:rgb=self.desired
                now=time.monotonic()
                if rgb!=last or now-last_at>=2:
                    payload=rgb_message(rgb)
                    if handle.write(payload)!=len(payload):raise OSError('Escriptura USB incompleta')
                    last=rgb;last_at=now
                    with self.lock:self.sent+=1;self.state='ready';self.last_sent=rgb
                # Drain the sketch's short acknowledgements so its output buffer
                # cannot fill and block Serial.println after prolonged use.
                waiting=min(4096,int(getattr(handle,'in_waiting',0)))
                if waiting:handle.read(waiting)
                self.stop.wait(self.period)
        except Exception as exc:failure=str(exc)
        finally:
            if handle is not None:
                try:
                    payload=rgb_message((0,0,0))
                    if handle.write(payload)!=len(payload):raise OSError('No s’ha confirmat l’ordre d’apagada USB')
                except Exception as exc:
                    if not failure:failure='No s’ha pogut enviar l’apagada: '+str(exc)
                try:handle.close()
                except Exception as exc:
                    if not failure:failure=str(exc)
            with self.lock:
                self.state='error' if failure else 'disconnected';self.error=failure


class LedRGB:
    def __init__(self,config=None,worker_factory=SerialRGB):
        self.config=LedConfig.parse(config);self.worker_factory=worker_factory;self.worker=None
        self.rgb=(0,0,0);self.xy=None;self.last_time=None;self.fade_at=None;self.fade_from=(0,0,0)
        self.test_until=0.;self.test_rgb=(0,0,0)
    def silence(self):
        self.rgb=(0,0,0);self.xy=None;self.last_time=None;self.fade_at=None;self.test_until=0.
        if self.worker is not None:self.worker.set_rgb(self.rgb)
    def disconnect(self):
        self.silence()
        if self.worker is None:return True
        if not self.worker.close():return False
        self.worker=None;return True
    def configure(self,data):
        cfg=LedConfig.parse(data)
        if cfg.port!=self.config.port and not self.disconnect():raise ValueError('El port LED encara s’està tancant; espera abans de canviar-lo')
        if cfg!=self.config:self.silence()
        self.config=cfg
    def connect(self):
        if not self.disconnect():raise ValueError('El port LED encara s’està tancant; no s’obrirà una segona connexió')
        self.worker=self.worker_factory(self.config.port).start()
    def test(self,rgb,now=None):
        if self.worker is None or not self.worker.is_running:raise ValueError('Connecta primer el port USB del LED')
        rgb_message(rgb);self.test_rgb=tuple(rgb);self.test_until=(time.monotonic() if now is None else now)+3
        self.worker.set_rgb(self.test_rgb)
    def tick(self,cards,active,muted=False,now=None):
        now=time.monotonic() if now is None else now
        if muted:
            self.silence();return self.rgb
        if now<self.test_until:
            self.rgb=self.test_rgb
        else:
            cfg=self.config;card=cards[cfg.card] if cfg.card<len(cards) else {}
            point=active.get(cfg.card) if cfg.enabled and card.get('visual')==12 and card.get('function') not in ('Cap acció','Activar zona espacial') else None
            if point is not None:
                x,y=map(float,point[:2])
                if not all(math.isfinite(v) for v in (x,y)):point=None
            if point is not None:
                dt=0 if self.last_time is None else max(0,min(.2,now-self.last_time))
                # Match the existing wheel's half-second position smoothing.
                if self.xy is None:self.xy=(x,y)
                else:
                    alpha=1-math.exp(-dt/.5);self.xy=tuple(a+(b-a)*alpha for a,b in zip(self.xy,(x,y)))
                self.rgb=wheel_rgb(*self.xy);self.fade_at=None
            else:
                if self.fade_at is None:self.fade_at=now;self.fade_from=self.rgb
                progress=1. if cfg.fade_out_s==0 else max(0.,min(1.,(now-self.fade_at)/cfg.fade_out_s))
                smooth=progress*progress*(3-2*progress)
                self.rgb=tuple(round(v*(1-smooth)) for v in self.fade_from)
                if progress>=1:self.xy=None
        self.last_time=now
        if self.worker is not None:self.worker.set_rgb(self.rgb)
        return self.rgb
