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
            hint=SelectorHint(c,step,(0,0,1920,1080),(0,0,1920,1080))
            self.assertEqual(c.create_text.call_args.args,(960,540))
            hint.hide()
            c.delete.assert_called_with("help")
            hint.show(retry=True)
            self.assertIn("다시",c.create_text.call_args.kwargs["text"])

    @patch("selector_hint.tk")
    def test_windows_panel_absolute(self,tk):
        panel=tk.Toplevel.return_value
        panel.winfo_reqwidth.return_value=420
        panel.winfo_reqheight.return_value=120
        place=MagicMock()
        hint=SelectorHint(MagicMock(),"event",(-1280,-144,3200,1224),
                          (-1280,-144,0,880),position=place)
        place.assert_called_once_with(panel,-850,308,420,120)
        hint.hide()
        self.assertEqual(panel.withdraw.call_count,2)
        hint.show(retry=True)
        self.assertEqual(place.call_count,2)
