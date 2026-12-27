import unittest
from datetime import datetime,timedelta
from energy_core import CapAwareCounter
from energy_safety import SafetyGate
from energy_settle import EnergySettler
from fast_capture import LiveFrameBuffer
from test_fast_capture import image

class Harness:
    """Drive real capture buffer + safety gate + settling + counter,
    preserving capture timestamps even when OCR/UI processing is delayed.
    """
    def __init__(self,delay=100):
        self.buf=LiveFrameBuffer()
        self.gate=SafetyGate()
        self.settle=EnergySettler(delay)
        self.counter=CapAwareCounter(1)
        self.start=datetime(2026,12,27,12)
        self.changes=[]
    def feed(self,ms,n,bar=None,turn=0,skip=False,cap=100):
        stamp=self.start+timedelta(milliseconds=ms)
        for snap in self.buf.observe(None if n is None else image(n),stamp,turn,bar,settle_ms=self.settle.delay_ms):
            if skip:continue
            pair=(n,cap)
            if not self.gate.check(pair,self.counter.last,self.counter.observed_max,snap.bar,snap.captured,defer_rise=True):
                self.settle.clear()
                continue
            if self.settle.offer(pair,(self.counter.last,self.counter.observed_max),snap.captured,snap.visit,snap.sequence):
                change=self.counter.feed_pair(pair)
                if change:self.changes.append(change)
    def baseline(self,n=80,bar=None):
        self.feed(0,n,bar)
        self.feed(40,n,bar)
        self.feed(80,n,bar)
        self.feed(120,n,bar)

class TestSettling(unittest.TestCase):
    def test_oscillating_five_point_spend(self):
        h=Harness();h.baseline(bar=.8)
        for t,n in [(160,78),(200,79),(240,77),(280,78),(320,75),(360,75),(400,75)]:
            h.feed(t,n,n/100)
        self.assertEqual((h.counter.last,h.counter.total),(80,0))
        h.feed(440,75,.75)
        self.assertEqual((h.counter.last,h.counter.total),(75,5))
        self.assertEqual([c.spent for c in h.changes],[0,5])
    def test_false_small_recovery_then_return(self):
        h=Harness();h.baseline()
        h.feed(160,81)
        h.feed(200,80)
        h.feed(320,80)
        self.assertEqual((h.counter.last,h.counter.total),(80,0))
    def test_same_turn_consumption_and_recovery(self):
        h=Harness();h.baseline(84,.84)
        for t,n in [(160,61),(200,61),(240,61),(280,61),(320,76),(360,76),(400,76),(440,76)]:
            h.feed(t,n,n/100,turn=0)
        self.assertEqual((h.counter.last,h.counter.total),(76,23))
        self.assertEqual([c.kind for c in h.changes],["baseline","spent","recovered"])
        self.assertEqual(h.changes[-1].current-h.changes[-1].previous,15)
    def test_zero_fault_then_legitimate_value(self):
        h=Harness();h.baseline()
        h.feed(160,0);h.feed(280,0);h.feed(400,0)
        self.assertEqual((h.counter.last,h.counter.total),(80,0))
        h.feed(440,60);h.feed(560,60)
        self.assertEqual((h.counter.last,h.counter.total),(60,20))
    def test_real_zero_requires_bar_and_stability(self):
        h=Harness();h.baseline(bar=.8)
        h.feed(160,0,0.)
        self.assertEqual(h.counter.total,0)
        h.feed(280,0,0.)
        self.assertEqual((h.counter.last,h.counter.total),(0,80))
    def test_home_visit_cannot_confirm_across_preview(self):
        h=Harness();h.baseline()
        h.feed(160,75)
        h.feed(200,None)
        h.feed(400,75)
        self.assertEqual(h.counter.total,0)
        h.feed(520,75)
        self.assertEqual(h.counter.total,5)
    def test_queue_gap_keeps_observed_endpoint(self):
        h=Harness();h.baseline()
        h.feed(160,75)
        h.feed(200,76,skip=True)
        h.feed(280,75)
        self.assertEqual(h.counter.total,5)
        h.feed(400,75)
        self.assertEqual(h.counter.total,5)
    def test_safety_reject_resets_timer(self):
        h=Harness();h.baseline(bar=.8)
        h.feed(160,75,.75)
        h.feed(200,75,.95) # number/bar mismatch; resets settle
        h.feed(280,75,.75)
        self.assertEqual(h.counter.total,0)
        h.feed(400,75,.75)
        self.assertEqual(h.counter.total,5)
    def test_longer_user_setting(self):
        h=Harness(300)
        for t in [0,120,240,360]:h.feed(t,80)
        for t in [400,520,640]:h.feed(t,75)
        self.assertEqual(h.counter.total,0)
        h.feed(760,75)
        self.assertEqual(h.counter.total,5)
    def test_duplicate_timestamps_do_not_confirm(self):
        t=datetime(2026,12,27)
        s=EnergySettler()
        for seq in range(8):
            self.assertFalse(s.offer((75,100),(80,100),t,1,seq))
        self.assertTrue(s.offer((75,100),(80,100),t+timedelta(milliseconds=100),1,8))
    def test_large_recovery_validated_once_not_double_wait(self):
        h=Harness();h.baseline(20)
        h.feed(160,70)
        self.assertEqual(h.counter.last,20)
        h.feed(280,70)
        self.assertEqual((h.counter.last,h.counter.total),(70,0))
    def test_quiet_retry_rate(self):
        b=LiveFrameBuffer();t=datetime(2026,12,27)
        frames=[]
        for ms in range(0,1201,40):
            frames.extend(b.observe(image(80),t+timedelta(milliseconds=ms)))
        times=[round((f.captured-t).total_seconds()*1000) for f in frames]
        self.assertEqual(times,[0,40,80,160,680,1200])
    def test_real_turn_change_not_required(self):
        h=Harness();h.baseline()
        h.feed(160,75,turn=0)
        h.feed(200,75,turn=1)
        h.feed(320,75,turn=1)
        self.assertEqual(h.counter.total,5)

if __name__=="__main__":unittest.main()
