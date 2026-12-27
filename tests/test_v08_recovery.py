import unittest
from datetime import datetime,timedelta
from PIL import Image,ImageDraw
from energy_safety import SafetyGate,event_reading_allowed
from energy_settle import EnergySettler,VALID_DELAYS
from energy_core import CapAwareCounter
from fast_capture import HomeGate,CaptureState,actual_view,LiveFrameBuffer
from test_fast_capture import image,marker
from test_energy_safety import gauge

class Harness:
    def __init__(self,n=60,cap=100):
        self.c=CapAwareCounter(1)
        self.c.feed_pair((n,cap))
        self.s=EnergySettler()
        self.g=SafetyGate()
        self.b=LiveFrameBuffer()
        self.t=datetime(2026,12,28)
        self.changes=[]
        self.cap=cap
    def feed(self,ms,n,bar=None,skip=False,view="home",evidence="strong"):
        stamp=self.t+timedelta(milliseconds=ms)
        snaps=self.b.observe(None if n is None else image(n),stamp,0,bar,view,settle_ms=self.s.delay_ms)
        for snap in snaps:
            if skip:continue
            pair=(n,self.cap)
            if snap.view=="event" and not event_reading_allowed(pair,snap.bar):
                self.s.clear()
                continue
            if not self.g.check(pair,self.c.last,self.c.observed_max,bar,stamp,defer_rise=True):
                self.s.clear();continue
            if self.s.offer(pair,(self.c.last,self.c.observed_max),stamp,snap.visit,snap.sequence,bar=bar,evidence=evidence,responsive=True):
                change=self.c.feed_pair(pair)
                if change:self.changes.append(change)

class TestV08(unittest.TestCase):
    def test_default_50_and_25ms_capture_confirmation(self):
        h=Harness()
        self.assertEqual(h.s.delay_ms,50)
        self.assertIn(50,VALID_DELAYS)
        h.feed(0,55)
        h.feed(25,55)
        self.assertEqual(h.c.last,60)
        h.feed(50,55)
        self.assertEqual((h.c.last,h.c.total),(55,5))
    def test_missing_animation_frames_count_only_observed_difference(self):
        h=Harness()
        h.feed(0,60);h.feed(25,55,skip=True);h.feed(50,50,skip=True)
        h.feed(75,45);h.feed(100,45);h.feed(125,45)
        self.assertEqual((h.c.last,h.c.total),(45,15))
    def test_loss_with_both_observed_endpoints_and_recovery(self):
        h=Harness()
        h.feed(0,55,skip=True);h.feed(25,50,skip=True)
        h.feed(50,45,.45)
        self.assertEqual(h.c.total,15)
        h.feed(75,55,.55,view="event")
        self.assertEqual((h.c.last,h.c.total),(55,15))
        h.feed(100,35,.35)
        self.assertEqual((h.c.last,h.c.total),(35,35))
        self.assertEqual([c.kind for c in h.changes],["spent","recovered","spent"])
        self.assertEqual(h.changes[1].current-h.changes[1].previous,10)
    def test_event_recovery_at_raised_maximum(self):
        h=Harness(65,cap=150)
        h.feed(0,75,.5,view="event")
        self.assertEqual((h.c.last,h.c.total),(75,0))
    def test_user_recovery_83_to_103_raised_cap_nearly_full(self):
        h=Harness(83,cap=108)
        h.feed(0,103,1.0)
        self.assertEqual((h.c.last,h.c.total),(103,0))
        self.assertEqual(h.changes[-1].current-h.changes[-1].previous,20)
    def test_recovery_without_gauge_seen_for_50ms(self):
        h=Harness(45)
        h.feed(0,55);h.feed(25,55);h.feed(50,55)
        self.assertEqual((h.c.last,h.c.total),(55,0))
    def test_event_mismatch_not_counted(self):
        h=Harness(45)
        h.feed(0,55,.45,view="event")
        h.feed(25,55,.45,view="event")
        h.feed(50,55,.45,view="event")
        self.assertEqual(h.c.last,45)
    def test_small_oscillation_50ms(self):
        h=Harness()
        for ms,n in [(0,58),(25,59),(50,57),(75,58),(100,55),(125,55)]:
            h.feed(ms,n,n/100)
        self.assertEqual(h.c.last,60)
        h.feed(150,55,.55)
        self.assertEqual((h.c.last,h.c.total),(55,5))
    def test_false_zero_never_accepted(self):
        h=Harness()
        for ms in [0,25,50,100]:h.feed(ms,0,.6)
        self.assertEqual((h.c.last,h.c.total),(60,0))

class TestEventView(unittest.TestCase):
    def setUp(self):
        self.home=marker()
        self.event=Image.new("RGB",self.home.size,"#f5efc0")
        ImageDraw.Draw(self.event).text((5,8),"EVENT RESULT",fill="black")
        self.other=Image.new("RGB",self.home.size,"#8c436a")
        ImageDraw.Draw(self.other).text((5,8),"TRAINING",fill="white")
        self.bounds=(0,0,240,100)
        self.rect=(0,0,*self.home.size)
        self.bar=(0,45,200,51)
        self.state=CaptureState(1,(10,60,70,80),self.rect,HomeGate(self.home),100,1,self.bounds,bar=self.bar,
                                event_anchor=self.rect,event_gate=HomeGate(self.event))
    def screen(self,ref,visible=True):
        im=Image.new("RGB",(240,100),"black")
        im.paste(ref,(0,0))
        if visible:im.paste(gauge(.55),(0,45))
        return im
    def test_home_and_registered_event_only(self):
        for ref,expected in [(self.home,"home"),(self.event,"event"),(self.other,"other")]:
            view,bar=actual_view(self.screen(ref),self.bounds,self.state,True,True)
            self.assertEqual(view,expected)
            if view!="other":self.assertAlmostEqual(bar,.55)
    def test_event_requires_bar_and_registration(self):
        self.assertEqual(actual_view(self.screen(self.event,False),self.bounds,self.state,True,True)[0],"other")
        self.assertEqual(actual_view(self.screen(self.event),self.bounds,self.state,False,True)[0],"other")
        self.assertEqual(actual_view(self.screen(self.event),self.bounds,self.state,True,False)[0],"other")

class TestGlyphGate(unittest.TestCase):
    def glyph(self,bg,dx=0,dy=0,other=False):
        im=Image.new("RGB",(42,20),bg)
        d=ImageDraw.Draw(im)
        # Synthetic UI glyphs only; no external game assets.
        if other:
            d.line([(5+dx,3+dy),(5+dx,15+dy),(19+dx,15+dy)],fill="white",width=2)
            d.line([(24+dx,3+dy),(35+dx,3+dy),(29+dx,15+dy)],fill="white",width=2)
        else:
            d.ellipse((5+dx,3+dy,15+dx,12+dy),outline="white",width=2)
            d.line([(5+dx,15+dy),(15+dx,15+dy)],fill="white",width=2)
            d.line([(22+dx,3+dy),(22+dx,15+dy)],fill="white",width=2)
            d.ellipse((25+dx,5+dy,35+dx,14+dy),outline="white",width=2)
        return im
    def test_brightness_and_title_background_change(self):
        ref=self.glyph("#253245")
        newer=self.glyph("#a25f98",dx=1)
        g=HomeGate(ref)
        color,edge=g.score(newer)
        self.assertTrue(color>15 or edge>.55)
        self.assertTrue(g.matches(newer))
        self.assertFalse(g.matches(self.glyph("#a25f98",other=True)))
    def test_event_template_can_use_strict_only(self):
        ref=self.glyph("#253245")
        self.assertFalse(HomeGate(ref,allow_glyph=False).matches(self.glyph("#a25f98",dx=1)))

if __name__=="__main__":unittest.main()
