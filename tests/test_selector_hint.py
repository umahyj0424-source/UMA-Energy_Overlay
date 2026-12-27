from unittest import TestCase
from unittest.mock import MagicMock,patch
from selector_hint import HINTS,SelectorHint,hint_layout

class HintTest(TestCase):
    def test_display_centers(self):
        self.assertEqual(hint_layout((0,0,1920,1080),(0,0,1920,1080))[:2],(960,540))
        bounds=(-1280,-144,3200,1224)
        self.assertEqual(hint_layout(bounds,(-1280,-144,0,880))[:2],(640,512))
        self.assertEqual(hint_layout(bounds,(0,0,1920,1080))[:2],(2240,684))

    def test_narrow_screen(self):
        self.assertLess(hint_layout((0,0,450,870),(0,0,450,870))[2],450)

    def test_instructions(self):
        self.assertEqual(set(HINTS),{"energy","bar","home","turn","event"})
        for step in HINTS:
            c=MagicMock()
            c.bbox.return_value=(0,0,200,120)
            hint=SelectorHint(c,step,(0,0,1920,1080),(0,0,1920,1080))
            self.assertEqual(c.create_text.call_count,3)
            self.assertEqual(c.create_text.call_args.args[0],960)
            c.move.assert_called_with("help",0,480)
            hint.hide()
            c.delete.assert_called_with("help")
            hint.show(retry=True)
            self.assertIn("다시",c.create_text.call_args.kwargs["text"])

    def test_first_drag(self):
        import tkinter as tk
        import sys
        from energy_overlay import App
        try:root=tk.Tk()
        except tk.TclError:
            if sys.platform=="win32":raise
            self.skipTest("Display unavailable")
        root.withdraw()
        app=App.__new__(App)
        app.root=root
        app.rect=app.target_rect=None
        try:
            with patch("energy_overlay.virtual_bounds",return_value=(0,0,800,520)), \
                 patch("energy_overlay.monitor_rect",return_value=(0,0,800,520)), \
                 patch.object(root,"after") as after:
                for kind in HINTS:
                    app._show_selector(kind)
                    root.update()
                    top=root.winfo_children()[0]
                    self.assertEqual(len(top.winfo_children()),1)
                    canvas=top.winfo_children()[0]
                    self.assertTrue(canvas.winfo_ismapped())
                    self.assertEqual(len(canvas.find_withtag("help")),4)
                    x1,y1,x2,y2=canvas.bbox("help")
                    self.assertAlmostEqual((y1+y2)/2,260,delta=2)
                    self.assertAlmostEqual((x1+x2)/2,400,delta=2)
                    canvas.event_generate("<ButtonPress-1>",x=400,y=260)
                    self.assertTrue(canvas.find_withtag("help"))
                    canvas.event_generate("<B1-Motion>",x=505,y=278)
                    self.assertFalse(canvas.find_withtag("help"))
                    canvas.event_generate("<ButtonRelease-1>",x=505,y=278)
                    self.assertFalse(top.winfo_exists())
                    after.assert_called()
        finally:
            root.destroy()
