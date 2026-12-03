import json,os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch
from test_camera import app_module as m
from atmo_primary import primary_engine

@unittest.skipUnless(os.name=='nt' or os.environ.get('DISPLAY'),'Requires graphical display')
class LedGuiTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=m.tk.Tk()
        with patch.object(m.mido,'get_output_names',return_value=[]):self.app=primary_engine(m,'Música')(self.root)
        self.app.window_layout_file=Path(self.temp.name)/'windows.json';self.app.finish_startup()
        self.app.arp_stop.set();self.app.arp_thread.join(1)
        self.errors=[];self.root.report_callback_exception=lambda typ,value,tb:self.errors.append(str(value))
    def tearDown(self):
        self.app.confirm_rule_discard=lambda:True;self.app.confirm_zone_discard=lambda:True
        for timer in self.root.tk.call('after','info'):self.root.tk.call('after','cancel',timer)
        self.app.close()
    def editor(self):
        with patch('atmo_led_editor.serial_ports',return_value=[('COM3','UNO')]):self.app.open_led_rgb()
        return self.app.led_editor
    def source(self):
        self.app.cards[0].update(function=m.MUTE_FUNCTION,channel=2,cc=119,visual=12,
            mute_fade=dict(enabled=True,cc=118,in_s=1.5,out_s=2.,level=100))
        self.app.load_card()
    def test_apply_led_keeps_music_visuals_and_midi_state_unchanged(self):
        self.source();before=json.dumps(self.app.cards);output=self.app.midi=Mock()
        editor=self.editor();editor.enabled.set(True);editor.fade.set('3,5')
        self.assertTrue(editor.apply());self.assertEqual(json.dumps(self.app.cards),before)
        output.send.assert_not_called();self.assertEqual(self.app.led_rgb.config.fade_out_s,3.5)
        self.app.led_rgb.tick(self.app.cards,{0:(1,.5,0)},now=10)
        self.assertEqual(max(self.app.led_rgb.rgb),255);output.send.assert_not_called()
    def test_project_roundtrip_restores_settings_without_opening_com(self):
        self.source();editor=self.editor();editor.enabled.set(True);self.assertTrue(editor.apply())
        path=Path(self.temp.name)/'led.json'
        with patch.object(m.filedialog,'asksaveasfilename',return_value=str(path)):self.assertTrue(self.app.save_project(True))
        self.assertTrue(editor.apply())  # Saving must not stale a still-open settings window.
        self.app.led_rgb.worker_factory=Mock();self.assertTrue(self.app.load_project_file(path))
        self.assertEqual(self.app.led_rgb.config.to_dict(),dict(enabled=True,port='COM3',card=0,fade_out_s=2.))
        self.app.led_rgb.worker_factory.assert_not_called()
        self.assertEqual(self.app.cards[0]['mute_fade']['cc'],118);self.assertEqual(self.app.cards[0]['visual'],12)
    def test_legacy_project_defaults_led_off_and_invalid_config_does_not_replace_project(self):
        path=Path(self.temp.name)/'legacy.json';path.write_text(json.dumps(dict(version=4,cards=self.app.cards)))
        self.assertTrue(self.app.load_project_file(path));self.assertFalse(self.app.led_rgb.config.enabled)
        before=json.dumps(self.app.cards);path.write_text(json.dumps(dict(version=4,cards=self.app.cards,led_rgb=dict(card=19))))
        with patch.object(m.messagebox,'showerror') as error:self.assertFalse(self.app.load_project_file(path))
        error.assert_called_once();self.assertEqual(json.dumps(self.app.cards),before)
    def test_source_must_be_existing_color_wheel_without_auto_changing_card(self):
        before=json.dumps(self.app.cards);editor=self.editor();editor.enabled.set(True)
        with patch('atmo_led_editor.messagebox.showerror') as error:self.assertFalse(editor.apply())
        error.assert_called_once();self.assertEqual(json.dumps(self.app.cards),before)
    def test_stale_dialog_cannot_edit_new_project(self):
        self.source();editor=self.editor();self.app.led_project_generation+=1
        with patch('atmo_led_editor.messagebox.showerror') as error:self.assertFalse(editor.apply())
        error.assert_called_once()
    def test_close_settings_does_not_disconnect_output_and_cancels_ui_timer(self):
        editor=self.editor();worker=self.app.led_rgb.worker=Mock();worker.snapshot.return_value=dict(state='ready',error='',sent=1,port='COM3',rgb=(1,2,3))
        self.app.led_window.destroy();self.root.update()
        self.assertIsNone(editor.timer);worker.close.assert_not_called();self.assertFalse(self.errors)
        self.app.led_rgb.worker=None
    def test_fade_works_with_preview_hidden_and_panic_is_immediate(self):
        self.source();self.app.led_rgb.configure(dict(enabled=True,card=0));self.app.visual_window.withdraw()
        self.app.led_rgb.tick(self.app.cards,{0:(1,.5,0)},now=10)
        self.app.led_rgb.tick(self.app.cards,{},now=11)
        self.assertGreater(max(self.app.led_rgb.tick(self.app.cards,{},now=12)),0)
        self.app.toggle_panic();self.assertEqual(self.app.led_rgb.rgb,(0,0,0))
        self.assertFalse(self.errors)
    def test_panic_blocks_manual_color_tests(self):
        editor=self.editor();self.app.muted=True
        with patch.object(self.app.led_rgb,'test') as test,patch('atmo_led_editor.messagebox.showerror') as error:
            editor.test((255,0,0));test.assert_not_called();error.assert_called_once()
    def test_apply_buttons_remain_accessible_at_high_dpi(self):
        for scale in (1,1.25,1.5):
            self.root.tk.call('tk','scaling',96/72*scale)
            self.editor();self.root.update()
            buttons=[]
            def visit(widget):
                for child in widget.winfo_children():
                    if child.winfo_class()=='TButton' and child.cget('text')=='APLICAR I CONNECTAR USB':buttons.append(child)
                    visit(child)
            visit(self.app.led_window);self.assertEqual(len(buttons),1)
            button=buttons[0];self.assertTrue(button.winfo_ismapped())
            self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),self.app.led_window.winfo_rooty()+self.app.led_window.winfo_height())
            self.app.led_window.destroy()
