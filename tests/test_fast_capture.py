import queue
import time
import unittest
from datetime import datetime
from PIL import Image,ImageDraw,ImageEnhance
from energy_core import EnergyCounter
from fast_capture import HomeGate, VisitBuffer, CaptureState, FastCapture, OCRJob, Snapshot, fingerprint


def image(n):
    im=Image.new("RGB",(64,24),(155,220,140))
    ImageDraw.Draw(im).text((5,5),f"{n}/100",fill="black")
    return im


def marker():
    im=Image.new("RGB",(88,32),"#72c3df")
    d=ImageDraw.Draw(im)
    d.rectangle((3,3,27,27),fill="#fdfcf0",outline="#3e869b",width=2)
    d.text((36,8),"SKILL",fill="#18314b")
    return im


class TestScreenGate(unittest.TestCase):
    def test_home_and_preview(self):
        im=marker()
        g=HomeGate(im)
        self.assertTrue(g.matches(im.copy()))
        self.assertTrue(g.matches(ImageEnhance.Brightness(im).enhance(.97)))
        preview=Image.new("RGB",im.size,"#a97735")
        ImageDraw.Draw(preview).text((35,9),"TRAIN",fill="white")
        self.assertFalse(g.matches(preview))
        self.assertFalse(g.matches(Image.new("RGB",(10,10),"black")))
    def test_uniform_reference(self):
        with self.assertRaises(ValueError):
            HomeGate(Image.new("RGB",(30,20),"white"))


class TestFastVisit(unittest.TestCase):
    def setUp(self):
        self.buf=VisitBuffer()
        self.stamp=datetime.now()
    def feed(self,im):
        return self.buf.observe(im,self.stamp)
    def test_single_frame_is_saved(self):
        self.assertEqual(self.feed(image(71)),[])
        saved=self.feed(None)
        self.assertEqual(len(saved),1)
        self.assertEqual(fingerprint(saved[0].image),fingerprint(image(71)))
        self.assertEqual(self.feed(None),[])
    def test_preview_never_submitted(self):
        g=HomeGate(marker())
        output=[]
        for current,anchor in [(100,marker()),(50,Image.new("RGB",marker().size,"red")),(80,Image.new("RGB",marker().size,"red")),(71,marker()),(60,Image.new("RGB",marker().size,"red"))]:
            output.extend(self.feed(image(current) if g.matches(anchor) else None))
        self.assertEqual([fingerprint(s.image) for s in output],[fingerprint(image(100)),fingerprint(image(71))])
    def test_same_frame_no_duplicate(self):
        self.feed(image(71))
        self.assertEqual(len(self.feed(image(71))),1)
        for _ in range(10):self.assertEqual(self.feed(image(71)),[])
        self.assertEqual(self.feed(None),[])
    def test_fallback_frames(self):
        self.feed(image(71));self.feed(image(70));self.feed(image(69))
        job=self.feed(None)[0]
        self.assertEqual(fingerprint(job.image),fingerprint(image(69)))
        self.assertEqual([fingerprint(a.image) for a in job.alternates],[fingerprint(image(70)),fingerprint(image(71))])


class TestSlowOCR(unittest.TestCase):
    def test_fifo_even_after_screen_changes(self):
        vals={fingerprint(image(n)):n for n in [100,71,45,72]}
        class SlowOCR:
            def read(self,im,cap):
                time.sleep(.035)
                v=vals.get(fingerprint(im))
                return ((v,cap),str(v)) if v is not None else (None,"bad")
        pipe=FastCapture(SlowOCR(),lambda state:False,interval=.02)
        try:
            pipe.set_state(CaptureState(1,(0,0,64,24),(0,25,88,57),HomeGate(marker()),100,1,(0,0,100,100)))
            # Inject queued snapshots representing brief, separate actual home
            # visits while the live screen is no longer home.
            for n in [100,71,45,72]:
                pipe.jobs.put_nowait(OCRJob(1,100,Snapshot(image(n),datetime.now())))
            seen=[]
            c=EnergyCounter(1)
            for _ in range(4):
                tag,stamp,result,raw,error,turn,bar,visit,sequence,evidence,view=pipe.results.get(timeout=2)
                self.assertIsNone(error)
                seen.append(result[0])
                c.feed(result[0])
            self.assertEqual(seen,[100,71,45,72])
            self.assertEqual(c.total,55)
            # OCR failure on a faded final frame: use prior home snapshot.
            bad=Image.new("RGB",(64,24),"black")
            pipe.jobs.put_nowait(OCRJob(1,100,Snapshot(bad,datetime.now(),(Snapshot(image(45),datetime.now()),))))
            self.assertEqual(pipe.results.get(timeout=2)[2],(45,100))
        finally:
            pipe.close()


if __name__=="__main__":
    unittest.main()
