import unittest
from datetime import datetime,timedelta
from PIL import Image,ImageDraw
from energy_core import CapAwareCounter
from energy_safety import SafetyGate,estimate_bar
from fast_capture import LiveFrameBuffer

def gauge(fraction,width=200,height=6):
    im=Image.new("RGB",(width,height),(118,118,118))
    for x in range(round(width*fraction)):
        for y in range(height):
            im.putpixel((x,y),(40,200,255) if x<width*.4 else (250,230,10))
    return im

class TestGauge(unittest.TestCase):
    def test_fractions(self):
        for fraction in (0,.02,.35,.60,.80,1):
            self.assertAlmostEqual(estimate_bar(gauge(fraction)),fraction,places=2)
    def test_invalid_strips(self):
        self.assertIsNone(estimate_bar(Image.new("RGB",(200,6),"white")))
        self.assertIsNone(estimate_bar(Image.new("RGB",(200,6),"black")))
        self.assertIsNone(estimate_bar(Image.new("RGB",(20,40),"cyan")))
        im=gauge(.4)
        ImageDraw.Draw(im).rectangle((120,0,160,5),fill="red")
        self.assertIsNone(estimate_bar(im))
    def test_capture_bar_changes_retrigger(self):
        buf=LiveFrameBuffer()
        im=Image.new("RGB",(64,24),"gray")
        t=datetime.now()
        self.assertEqual(buf.observe(im,t,bar=.8)[0].bar,.8)
        self.assertEqual(buf.observe(im,t+timedelta(milliseconds=40),bar=.8)[0].bar,.8)
        self.assertEqual(buf.observe(im,t+timedelta(milliseconds=80),bar=.6)[0].bar,.6)

class TestSafety(unittest.TestCase):
    def setUp(self):
        self.g=SafetyGate()
        self.c=CapAwareCounter(1)
        self.stamp=datetime.now()
    def feed(self,n,bar=None,cap=100,ms=40):
        self.stamp+=timedelta(milliseconds=ms)
        if self.g.check((n,cap),self.c.last,self.c.observed_max,bar,self.stamp):
            self.c.feed_pair((n,cap))
    def test_reported_glitch_no_bar(self):
        self.feed(80)
        for _ in range(8):self.feed(0,ms=500)
        self.assertEqual((self.c.last,self.c.total),(80,0))
        self.assertTrue(self.g.held.manual_allowed)
        self.feed(60)
        self.assertEqual((self.c.last,self.c.total),(60,20))
    def test_reported_glitch_with_bar(self):
        self.feed(80,.80)
        self.feed(0,.80)
        self.assertEqual((self.c.last,self.c.total),(80,0))
        self.assertFalse(self.g.held.manual_allowed)
        self.feed(60,.60)
        self.feed(75,.75)
        self.assertEqual((self.c.last,self.c.total),(75,20))
        self.assertIsNone(self.g.held)
    def test_real_zero_with_empty_bar(self):
        self.feed(80,.8)
        self.feed(0,.0)
        self.assertEqual((self.c.last,self.c.total),(0,80))
    def test_large_drop_valid_bar(self):
        self.feed(90,.9)
        self.feed(30,.3)
        self.assertEqual((self.c.last,self.c.total),(30,60))
    def test_large_drop_without_bar(self):
        self.feed(90)
        self.feed(30)
        self.assertEqual((self.c.last,self.c.total),(90,0))
    def test_preview_like_mismatch(self):
        self.feed(80,.8)
        self.feed(60,.83)
        self.assertEqual((self.c.last,self.c.total),(80,0))
    def test_fast_spend_recover(self):
        self.feed(84,.78,108)
        self.feed(61,.56,108)
        self.feed(76,.70,108)
        self.assertEqual((self.c.last,self.c.total),(76,23))
    def test_false_rise_without_bar(self):
        self.feed(20)
        self.feed(100)
        self.feed(20)
        self.assertEqual((self.c.last,self.c.total),(20,0))
    def test_large_recovery_without_bar(self):
        self.feed(20)
        self.feed(70)
        self.feed(70,ms=150)
        self.assertEqual((self.c.last,self.c.total),(70,0))
    def test_new_baseline_zero_without_bar(self):
        self.feed(0)
        self.assertIsNone(self.c.last)
        self.feed(30)
        self.assertEqual((self.c.last,self.c.total),(30,0))
    def test_held_warning_and_failed_ocr(self):
        self.feed(80)
        self.feed(0)
        self.g.failed()
        self.assertFalse(self.g.held.manual_allowed)
        self.g.clear()
        self.assertIsNone(self.g.held)

if __name__=="__main__":unittest.main()
