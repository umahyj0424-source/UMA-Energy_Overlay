import unittest
from datetime import datetime,timedelta
from PIL import Image
from energy_core import CapAwareCounter,EnergyOCR
from energy_safety import SafetyGate
from energy_settle import EnergySettler
from fast_capture import LiveFrameBuffer
from test_fast_capture import image

class TestBarAwareOCR(unittest.TestCase):
    def scan(self,outcomes,bar=None,known=100):
        reader=EnergyOCR("mock")
        values=iter(outcomes)
        reader._read=lambda _:next(values,"")
        return reader.read_checked(Image.new("RGB",(55,18),"green"),None,bar,known)
    def test_continue_after_two_wrong_votes(self):
        pair,_,strength=self.scan(["65/100","65/100","45/100","45/100"],.45)
        self.assertEqual((pair,strength),((45,100),"strong"))
    def test_continue_after_moderate_bar_error(self):
        pair,_,strength=self.scan(["55/100","55/100","45/100","45/100"],.45)
        self.assertEqual((pair,strength),((45,100),"strong"))
    def test_single_full_pair_with_known_cap_and_bar(self):
        pair,_,strength=self.scan(["45/100"],.45)
        self.assertEqual((pair,strength),((45,100),"weak"))
    def test_single_pair_without_known_cap_rejected(self):
        self.assertIsNone(self.scan(["45/100"],.45,known=None)[0])
    def test_partial_denominator_never_invented(self):
        self.assertIsNone(self.scan(["45/1","45/1"],.45)[0])
    def test_competing_near_values_not_guessed(self):
        self.assertIsNone(self.scan(["44/100","45/100"],.45)[0])
    def test_mismatch_retained_only_for_rejection(self):
        pair,_,strength=self.scan(["0/100","0/100"],.65)
        self.assertEqual((pair,strength),((0,100),"weak"))
        self.assertFalse(SafetyGate().check(pair,65,100,.65))

class TestResponsiveCounting(unittest.TestCase):
    def setUp(self):
        self.gate=SafetyGate()
        self.settle=EnergySettler(100)
        self.counter=CapAwareCounter(1)
        self.counter.feed_pair((65,100))
        self.start=datetime(2026,12,27)
        self.buf=LiveFrameBuffer()
    def feed(self,ms,n,bar=None,evidence="strong"):
        t=self.start+timedelta(milliseconds=ms)
        for snap in self.buf.observe(None if n is None else image(n),t,0,bar,settle_ms=self.settle.delay_ms):
            pair=(n,100)
            if not self.gate.check(pair,self.counter.last,self.counter.observed_max,bar,t,defer_rise=True):
                self.settle.clear()
                continue
            if self.settle.offer(pair,(self.counter.last,self.counter.observed_max),t,snap.visit,snap.sequence,
                                  bar=bar,evidence=evidence,responsive=True):
                self.counter.feed_pair(pair)
    def test_user_65_to_45_single_bar_supported_frame(self):
        self.feed(0,45,.46)
        self.assertEqual((self.counter.last,self.counter.total),(45,20))
        self.feed(40,None)
        self.feed(80,60,.60)
        self.assertEqual((self.counter.last,self.counter.total),(60,20))
    def test_user_65_to_45_without_bar_two_captures(self):
        self.feed(0,45)
        self.assertEqual(self.counter.last,65)
        self.feed(40,45)
        self.assertEqual((self.counter.last,self.counter.total),(45,20))
    def test_weak_requires_full_settling(self):
        self.feed(0,45,.45,"weak")
        self.feed(40,45,.45,"weak")
        self.assertEqual(self.counter.last,65)
        self.feed(120,45,.45,"weak")
        self.assertEqual((self.counter.last,self.counter.total),(45,20))
    def test_bad_zero_stays_blocked(self):
        for t in (0,40,120,240):self.feed(t,0,.65)
        self.assertEqual((self.counter.last,self.counter.total),(65,0))
    def test_true_zero_needs_full_settling(self):
        self.feed(0,0,0)
        self.feed(40,0,0)
        self.assertEqual(self.counter.last,65)
        self.feed(120,0,0)
        self.assertEqual((self.counter.last,self.counter.total),(0,65))
    def test_small_jitter_unchanged(self):
        for ms,n in [(0,63),(40,64),(80,62),(120,63),(160,60),(200,60),(240,60)]:
            self.feed(ms,n,n/100)
        self.assertEqual((self.counter.last,self.counter.total),(65,0))
        self.feed(280,60,.60)
        self.assertEqual((self.counter.last,self.counter.total),(60,5))
    def test_bar_mismatch_never_accelerates(self):
        self.feed(0,45,.65)
        self.feed(40,45,.65)
        self.assertEqual(self.counter.last,65)
    def test_weak_first_then_strong_unverified_cannot_fast_confirm(self):
        self.feed(0,45,None,"weak")
        self.feed(40,45,None,"strong")
        self.assertEqual(self.counter.last,65)
        self.feed(120,45,None,"strong")
        self.assertEqual((self.counter.last,self.counter.total),(45,20))
    def test_extreme_drop_without_bar_stays_blocked(self):
        for t in [0,40,120,240]:self.feed(t,15,None)
        self.assertEqual((self.counter.last,self.counter.total),(65,0))

if __name__=="__main__":unittest.main()
