import math,threading,time,unittest
from unittest.mock import Mock
from atmo_led_rgb import LedConfig,LedRGB,SerialRGB,wheel_rgb,rgb_message


def wait_for(predicate,seconds=2):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if predicate():return True
        time.sleep(.005)
    return predicate()

class FakeSerial:
    def __init__(self):self.writes=[];self.owners=[];self.closed=False;self.in_waiting=0;self.acks=0
    def write(self,data):
        self.owners.append(threading.current_thread().name);self.writes.append(data);return len(data)
    def read(self,n):self.acks+=n;self.in_waiting=0;return b'X'*n
    def close(self):self.closed=True;self.owners.append(threading.current_thread().name)

class LedModelTests(unittest.TestCase):
    def setUp(self):
        self.cards=[dict(function='Nota MIDI',visual=12) for _ in range(16)]
        self.led=LedRGB(dict(enabled=True,card=2,fade_out_s=2.,port='COM3'))
    def test_legacy_defaults_are_disabled_and_roundtrip_is_explicit(self):
        self.assertFalse(LedConfig.parse().enabled)
        self.assertEqual(LedConfig.parse(self.led.config.to_dict()),self.led.config)
    def test_invalid_configuration_is_rejected(self):
        for value in ([],dict(card=-1),dict(card=16),dict(card=True),dict(enabled=1),dict(port=''),dict(port='COM3\n'),dict(fade_out_s=math.nan),dict(fade_out_s=math.inf),dict(fade_out_s=-1),dict(fade_out_s=True),dict(brightness=.5)):
            with self.subTest(value=value),self.assertRaises(ValueError):LedConfig.parse(value)
    def test_protocol_matches_existing_sketch(self):
        self.assertEqual(rgb_message((0,180,80)),b'0 180 80\n')
        for value in ((-1,0,0),(0,256,0),(0,0),(True,0,0),(1.2,0,0)):
            with self.assertRaises(ValueError):rgb_message(value)
    def test_wheel_hue_matches_existing_cv2_projection_but_brightness_is_full(self):
        import cv2,numpy as np
        for x,y in ((1,.5),(.5,0),(0,.5),(.5,1),(.2,.3),(.5,.5)):
            hue=int(((math.degrees(math.atan2((.5-y)*2,(x-.5)*2))+360)%360)/2)%180
            expected=cv2.cvtColor(np.uint8([[[hue,240,255]]]),cv2.COLOR_HSV2RGB)[0,0]
            actual=wheel_rgb(x,y)
            self.assertTrue(all(abs(int(a)-b)<=1 for a,b in zip(expected,actual)))
            self.assertEqual(max(actual),255)
    def test_radius_never_dims_led_and_other_card_cannot_take_over(self):
        for p in ((.51,.5,0),(.7,.5,0),(1,.5,0)):
            self.led.xy=None;self.assertEqual(max(self.led.tick(self.cards,{2:p,0:(0,.5,0)},now=10)),255)
        self.assertEqual(self.led.rgb,wheel_rgb(1,.5))
    def test_fade_starts_once_reaches_half_and_black_and_keeps_hue(self):
        color=self.led.tick(self.cards,{2:(1,.5,0)},now=10)
        self.assertEqual(self.led.tick(self.cards,{},now=11),color)
        half=self.led.tick(self.cards,{},now=12)
        self.assertEqual(half,tuple(round(c*.5) for c in color))
        self.assertEqual(self.led.tick(self.cards,{},now=13),(0,0,0))
        self.assertEqual(self.led.tick(self.cards,{},now=100),(0,0,0))
    def test_reentry_during_fade_returns_to_full_without_delayed_black(self):
        self.led.tick(self.cards,{2:(1,.5,0)},now=10);self.led.tick(self.cards,{},now=11)
        self.led.tick(self.cards,{},now=12)
        self.assertEqual(max(self.led.tick(self.cards,{2:(1,.5,0)},now=12.1)),255)
        self.assertEqual(max(self.led.tick(self.cards,{2:(1,.5,0)},now=14)),255)
    def test_nonchromatic_visual_or_disabled_card_fades_out(self):
        for change in (dict(visual=0),dict(function='Cap acció'),dict(function='Activar zona espacial')):
            self.cards[2]=dict(function='Nota MIDI',visual=12)
            self.led.tick(self.cards,{2:(1,.5,0)},now=10);self.cards[2].update(change)
            self.led.tick(self.cards,{2:(1,.5,0)},now=11)
            self.assertEqual(self.led.tick(self.cards,{2:(1,.5,0)},now=13),(0,0,0))
    def test_panic_and_configuration_change_are_immediate_black(self):
        self.led.tick(self.cards,{2:(1,.5,0)},now=10)
        self.assertEqual(self.led.tick(self.cards,{2:(1,.5,0)},muted=True,now=10.1),(0,0,0))
        self.led.tick(self.cards,{2:(1,.5,0)},now=11)
        self.led.configure(dict(enabled=True,card=3));self.assertEqual(self.led.rgb,(0,0,0))
    def test_manual_test_expires_and_panic_cancels_it(self):
        self.led.worker=Mock();self.led.worker.is_running=True
        self.led.test((0,255,0),now=10)
        self.assertEqual(self.led.tick(self.cards,{},now=11),(0,255,0))
        self.led.tick(self.cards,{},now=13);self.assertEqual(self.led.tick(self.cards,{},now=15),(0,0,0))
        self.led.test((255,0,0),now=20)
        self.assertEqual(self.led.tick(self.cards,{},muted=True,now=20.1),(0,0,0))
        self.assertEqual(self.led.test_until,0)
    def test_still_closing_worker_does_not_open_second_handle(self):
        factory=Mock();self.led.worker_factory=factory;worker=self.led.worker=Mock();worker.close.return_value=False
        with self.assertRaises(ValueError):self.led.connect()
        factory.assert_not_called();self.assertIs(self.led.worker,worker)
    def test_disconnected_test_requires_explicit_connection(self):
        with self.assertRaises(ValueError):self.led.test((255,0,0))

class SerialWorkerTests(unittest.TestCase):
    def worker(self,handle=None,**options):
        handle=handle or FakeSerial();worker=SerialRGB('COM3',factory=lambda _:handle,boot_s=0,period=.005,**options).start()
        self.addCleanup(worker.close);return worker,handle
    def test_worker_owns_io_deduplicates_and_sends_black_on_close(self):
        worker,handle=self.worker();self.assertTrue(wait_for(lambda:worker.snapshot()['state']=='ready'))
        worker.set_rgb((255,0,0));self.assertTrue(wait_for(lambda:b'255 0 0\n' in handle.writes))
        for _ in range(200):worker.set_rgb((255,0,0))
        time.sleep(.03);self.assertEqual(handle.writes.count(b'255 0 0\n'),1)
        self.assertTrue(worker.close());self.assertEqual(handle.writes[-1],b'0 0 0\n');self.assertTrue(handle.closed)
        self.assertTrue(all(name=='atmo-led-usb' for name in handle.owners))
    def test_busy_port_is_reported_without_reconnect_loop(self):
        factory=Mock(side_effect=OSError('COM3 occupied'))
        worker=SerialRGB('COM3',factory=factory,boot_s=0).start();self.addCleanup(worker.close)
        self.assertTrue(wait_for(lambda:not worker.is_running));factory.assert_called_once()
        self.assertEqual(worker.snapshot()['state'],'error');self.assertIn('occupied',worker.snapshot()['error'])
    def test_short_write_errors_and_does_not_queue_colors(self):
        handle=FakeSerial();handle.write=lambda _:0
        worker,_=self.worker(handle);self.assertTrue(wait_for(lambda:not worker.is_running))
        self.assertEqual(worker.snapshot()['state'],'error');self.assertTrue(handle.closed)
    def test_boot_wait_is_interruptible_and_only_latest_color_is_sent(self):
        handle=FakeSerial();worker=SerialRGB('COM3',factory=lambda _:handle,boot_s=.06,period=.005).start();self.addCleanup(worker.close)
        for i in range(100):worker.set_rgb((i,0,0))
        self.assertTrue(wait_for(lambda:worker.snapshot()['state']=='ready'))
        self.assertEqual(handle.writes[0],b'99 0 0\n')
        second=SerialRGB('COM4',factory=lambda _:FakeSerial(),boot_s=10).start();self.addCleanup(second.close)
        start=time.monotonic();self.assertTrue(second.close());self.assertLess(time.monotonic()-start,.5)
    def test_sketch_acknowledgements_are_drained(self):
        handle=FakeSerial();handle.in_waiting=240
        worker,_=self.worker(handle);self.assertTrue(wait_for(lambda:handle.acks==240))
    def test_hung_write_does_not_block_set_rgb_or_snapshot(self):
        entered=threading.Event();release=threading.Event();handle=FakeSerial();original=handle.write
        def write(data):entered.set();release.wait(2);return original(data)
        handle.write=write;worker,_=self.worker(handle);self.addCleanup(release.set)
        self.assertTrue(entered.wait(1));start=time.monotonic();worker.set_rgb((1,2,3));worker.snapshot()
        self.assertLess(time.monotonic()-start,.1);self.assertFalse(worker.close(.01))
        release.set();self.assertTrue(wait_for(lambda:not worker.is_running))
    def test_real_pyserial_loop_transport(self):
        import serial
        handle=serial.serial_for_url('loop://',baudrate=115200,timeout=0,write_timeout=.2)
        worker,_=self.worker(handle)
        worker.set_rgb((0,180,80));self.assertTrue(wait_for(lambda:worker.snapshot()['state']=='ready'))
        self.assertGreaterEqual(worker.snapshot()['sent'],1);self.assertTrue(worker.close());self.assertFalse(handle.is_open)
