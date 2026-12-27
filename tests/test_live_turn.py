import unittest
from datetime import datetime,timedelta
from PIL import Image,ImageDraw
from energy_core import CapAwareCounter
from fast_capture import LiveFrameBuffer,FastCapture,CaptureState,HomeGate
from turn_tracker import TurnTracker,turn_mask,mask_distance
from test_fast_capture import image,marker


def date_label(label):
    im=Image.new("RGB",(110,24),(174,209,232))
    ImageDraw.Draw(im).text((6,6),label,fill=(130,98,73),stroke_width=1,stroke_fill="white")
    return im


class TestImmediate(unittest.TestCase):
    def test_same_turn_spend_and_recovery_not_lost(self):
        buf=LiveFrameBuffer()
        counter=CapAwareCounter(1)
        start=datetime.now()
        values=[84,61,76,76,52,65]
        observed=[]
        for i,v in enumerate(values):
            snapshots=buf.observe(image(v),start+timedelta(milliseconds=i*40),turn=0)
            for snap in snapshots:
                observed.append(v)
                self.assertEqual(snap.turn,0)
                counter.feed_pair((v,108))
        self.assertEqual(observed,[84,61,76,76,52,65])
        self.assertEqual(counter.total,47)
        self.assertEqual(counter.last,65)
    def test_preview_and_retry(self):
        b=LiveFrameBuffer()
        t=datetime.now()
        self.assertEqual(len(b.observe(image(84),t,0)),1)
        self.assertEqual(len(b.observe(image(84),t+timedelta(milliseconds=40),0)),1)
        self.assertEqual(len(b.observe(image(84),t+timedelta(milliseconds=500),0)),1)
        self.assertEqual(b.observe(None,t),[])
        self.assertEqual(len(b.observe(image(61),t,0)),1)
    def test_live_queue_drops_with_visible_warning_counter(self):
        class OCR:
            def read(self,im,cap):return (None,"bad")
        p=FastCapture(OCR(),lambda state:False,queue_limit=3)
        try:
            p.stop.set()
            p.ocr_thread.join(timeout=.4)
            state=CaptureState(7,(0,0,64,24),(0,25,88,57),HomeGate(marker()),108,1,(0,0,100,100))
            p.set_state(state)
            for i in range(6):
                snaps=LiveFrameBuffer().observe(image(i),datetime.now(),0)
                p._emit(state,snaps)
            self.assertEqual(p.jobs.qsize(),3)
            self.assertEqual(p.dropped,3)
        finally:p.close()


class TestTurn(unittest.TestCase):
    def test_turn_change_independent_of_energy(self):
        t=TurnTracker()
        a=date_label("2 FIRST HALF");b=date_label("2 SECOND HALF");c=date_label("3 FIRST HALF")
        self.assertIsNone(t.observe(a))
        self.assertEqual(t.observe(a),0)
        self.assertEqual(t.observe(a),0)
        self.assertIsNone(t.observe(None))
        self.assertIsNone(t.observe(b))
        self.assertEqual(t.observe(b),1)
        self.assertEqual(t.observe(b),1)
        self.assertIsNone(t.observe(c))
        self.assertEqual(t.observe(c),2)
    def test_transient_label_is_not_turn(self):
        t=TurnTracker()
        a=date_label("2 FIRST HALF");b=date_label("2 SECOND HALF")
        t.observe(a);t.observe(a)
        self.assertIsNone(t.observe(b))
        self.assertEqual(t.observe(a),0)
        self.assertEqual(t.count,0)
    def test_empty_label_rejected(self):
        self.assertIsNone(turn_mask(Image.new("RGB",(110,24),"white")))


if __name__=="__main__":unittest.main()
