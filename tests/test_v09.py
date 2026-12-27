from datetime import datetime, timedelta
from queue import Queue
from types import SimpleNamespace
import unittest
from PIL import Image, ImageDraw

from energy_core import CapAwareCounter
from energy_overlay import App
from energy_safety import SafetyGate
from energy_settle import EnergySettler
from fast_capture import actual_view, CaptureState
from small_moves import SmallMoves
from transition import RecentDelta, TransitionCheck
from test_energy_safety import gauge


class Replay(App):
    """Run production result handling with capture timestamps and without Tk."""
    def __init__(self):
        noop=lambda *a,**k:None
        self.closed=False
        self.running=self.transitions=True
        self.epoch=self.turn_revision=self.failures=self.frame_loss_total=0
        self.publish=self.refresh=self.refresh_safety=self.poll_hotkeys=noop
        self.status=self.follow_target=noop
        self.read_label=self.root=SimpleNamespace(configure=noop,after=noop)
        self.pipeline=SimpleNamespace(results=Queue(),pending=lambda:0,
            turn_status=(0,None),status=(0,'other'),fault=None,ocr=None,dropped=0)
        self.counter=CapAwareCounter(1)
        self.recent_delta=RecentDelta()
        self.small=SmallMoves()
        self.extra=TransitionCheck()
        self.safety=SafetyGate()
        self.settler=EnergySettler(50)
        self.last_recovered=self.last_spent=self.latency_ms=None
        self.changes=[]
        self.seq=0

    def log(self,kind,prev,now,spent,stamp):
        if kind!='ocr_failed':
            self.changes.append((stamp,kind,prev,now,spent,self.counter.total))

    def enqueue(self,stamp,pair,bar,view='home',visit=1,evidence='strong',turn=None):
        self.seq+=1
        self.pipeline.results.put((0,stamp,pair,'',None,turn,bar,visit,self.seq,evidence,view))

    def steps(self,values,spacing=80,cap=100):
        for j,n in enumerate(values):
            for k in (0,25,50):
                self.enqueue(datetime(2020,1,1)+timedelta(milliseconds=j*spacing+k),
                             (n,cap),n/cap)
        self.tick()
        return self.counter.last,self.counter.total,self.last_spent,self.last_recovered


class TestBurst(unittest.TestCase):
    def test_alternating(self):
        a=Replay()
        self.assertEqual(a.steps([60,58,59,57,58,56,57]),(57,3,3,None))
        self.assertEqual(len(a.changes),2)

    def test_net_five(self):
        self.assertEqual(Replay().steps([60,58,59,57,58,56,57,55,56,54,55]),(55,5,5,None))

    def test_return_to_same_and_recovery(self):
        self.assertEqual(Replay().steps([60,58,60,59,60]),(60,0,None,None))
        self.assertEqual(Replay().steps([60,62,61,63,62]),(62,0,None,2))

    def test_big_recovery_after_noisy_drop(self):
        for recovery in (5,10,20):
            n=57+recovery
            self.assertEqual(Replay().steps([60,58,59,57,n,n-15]),(n-15,18,15,recovery))

    def test_slow_or_unrelated_moves(self):
        self.assertEqual(Replay().steps([60,58,59,57],180),(57,4,2,1))
        self.assertEqual(Replay().steps([60,45,55,35]),(35,35,20,10))

    def test_boundaries(self):
        s=SmallMoves()
        t=datetime(2020,1,1)
        self.assertFalse(s.offer((58,100),60,100,t,1))
        self.assertFalse(s.expire(t+timedelta(milliseconds=150)))
        self.assertEqual(s.offer((59,100),60,100,t+timedelta(milliseconds=150),2),[((58,100),t)])
        self.assertEqual(len(s.offer((58,104),58,100,t+timedelta(milliseconds=160),2)),2)
        self.assertFalse(s.finish())
        s.offer((58,100),60,100,t)
        s.clear()
        self.assertFalse(s.finish())

    def test_display_groups_same_direction_and_separates_reversal(self):
        self.assertEqual(Replay().steps([51,59,74,81,66]),(66,15,15,30))


class TestTransition(unittest.TestCase):
    def test_71_56_44(self):
        a=Replay()
        for ms,n in [(0,71),(50,71),(150,56),(230,56),(800,44),(900,44)]:
            a.enqueue(datetime(2020,1,1)+timedelta(milliseconds=ms),(n,108),n/108,
                      'transition' if ms>=150 else 'home')
        a.tick()
        self.assertEqual([c[4] for c in a.changes],[0,15,12])
        self.assertEqual(a.counter.total,27)

    def test_rejects_unsafe(self):
        for n,cap,bar,strength in [(0,108,0,'strong'),(69,108,69/108,'strong'),
              (24,108,24/108,'strong'),(56,100,.56,'strong'),(56,108,.2,'strong'),
              (56,108,None,'strong'),(56,108,.52,'weak')]:
            s=TransitionCheck()
            for ms in (0,80,170):
                self.assertFalse(s.accept((n,cap),(71,108),bar,strength,1,
                    datetime(2020,1,1)+timedelta(milliseconds=ms)))

    def test_switch_and_gap(self):
        s=TransitionCheck()
        for ms,visit,ok in [(0,1,False),(60,1,False),(80,2,False),
                             (301,2,False),(381,2,True)]:
            self.assertEqual(s.accept((56,108),(71,108),.52,'strong',visit,
                datetime(2020,1,1)+timedelta(milliseconds=ms)),ok)

    def test_preview_and_toggle(self):
        def view(color,home,on=True):
            img=Image.new('RGB',(200,40),'white')
            img.paste(gauge(.52),(0,0))
            ImageDraw.Draw(img).rectangle((20,19,30,29),fill=color)
            state=CaptureState(1,(0,10,100,35),(101,10,140,35),
                SimpleNamespace(matches=lambda i:home),None,1,(0,0,200,40),
                bar=(0,0,200,6),known_cap=108,transitions=on)
            return actual_view(img,state.window,state,False,True)[0]
        for color in [(48,140,230),(240,130,50)]:
            self.assertEqual(view(color,True),'other')
            self.assertEqual(view(color,False),'other')
        self.assertEqual(view((123,85,50),False),'transition')
        self.assertEqual(view((123,85,50),False,False),'other')
        self.assertEqual(view((123,85,50),True),'home')
