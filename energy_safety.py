"""Independent pixel gauge and conservative gate before cumulative counting."""
from __future__ import annotations
from dataclasses import dataclass
from PIL import Image

def bar_rect_valid(rect):
    return (isinstance(rect,(list,tuple)) and len(rect)==4
            and all(isinstance(v,int) for v in rect)
            and 48<=rect[2]-rect[0]<=800 and 4<=rect[3]-rect[1]<=36
            and rect[2]-rect[0]>=5*(rect[3]-rect[1]))

def estimate_bar(image: Image.Image) -> float | None:
    """One short horizontal strip INSIDE the full bar, above the numbers.
    Filled pixels are saturated; empty pixels are mid-gray. Require a
    single left-to-right transition, not unrelated text/white borders.
    """
    rgb=image.convert("RGB")
    w,h=rgb.size
    if not bar_rect_valid((0,0,w,h)):return None
    pix=rgb.load()
    columns=[]
    for x in range(w):
        filled=empty=0
        for y in range(h):
            r,g,b=pix[x,y]
            hi,lo=max(r,g,b),min(r,g,b)
            if hi-lo>=35 and hi>=90:filled+=1
            elif hi-lo<=24 and 65<=hi<=190:empty+=1
        if filled>=h*.6:columns.append(1)
        elif empty>=h*.6:columns.append(0)
        else:columns.append(None)
    known=sum(v is not None for v in columns)
    if known/w<.90:return None
    # Choose the boundary minimizing conflicting known columns.
    right=sum(v==1 for v in columns)
    left=0
    best=(right,0)
    for i,v in enumerate(columns,1):
        if v==0:left+=1
        elif v==1:right-=1
        if left+right<best[0]:best=(left+right,i)
    errors,boundary=best
    if errors>w*.045:return None
    # If all the known columns are colored, include uncertain rounded end.
    if all(v!=0 for v in columns):return 1.0
    if all(v!=1 for v in columns):return 0.0
    return boundary/w

@dataclass(frozen=True)
class HeldReading:
    pair: tuple[int,int]
    reason: str
    manual_allowed: bool

class SafetyGate:
    """Only returns accepted actual values. Last confirmed state lives in
    the counter so rejected OCR can never become a new counting baseline.
    """
    def __init__(self):
        self.clear()

    def clear(self):
        self.held: HeldReading | None=None
        self._rise=None

    def check(self,pair,previous,previous_max,bar,stamp=None,*,defer_rise=False):
        now,cap=pair
        self.held=None
        # Range normally already guaranteed by OCR; keep it here too.
        if not 50<=cap<=200 or not 0<=now<=cap:
            self._rise=None
            return False
        same_cap=previous_max==cap and previous is not None
        difference=now-previous if same_cap else 0
        extreme_drop=same_cap and -difference>=min(40,cap*.35)
        extreme_rise=same_cap and difference>=min(40,cap*.35)
        zero=now==0 and (previous!=0 or not same_cap)
        if bar is not None:
            self._rise=None
            # An empty reading needs an almost completely empty bar;
            # significant changes use tighter agreement than ordinary ones.
            tolerance=.035 if now==0 else .085 if (extreme_drop or extreme_rise) else .12
            if abs(now/cap-bar)>tolerance:
                self.held=HeldReading(pair,f"바 {bar:.0%} / 숫자 {now/cap:.0%} 불일치",False)
                return False
            return True
        if zero or extreme_drop:
            self._rise=None
            self.held=HeldReading(pair,"0 또는 큰 감소 · 체력바 검증 필요",True)
            return False
        if extreme_rise and not defer_rise:
            # Two *captures*, not two OCR variants of the same image.
            if self._rise is None or self._rise[0]!=pair:
                self._rise=(pair,stamp)
            first=self._rise[1]
            if stamp is None or first is None or (stamp-first).total_seconds()<.12:
                self.held=HeldReading(pair,"큰 회복 · 다음 화면 확인 대기",True)
                return False
        self._rise=None
        return True

    def failed(self):
        self._rise=None
        # Retain warning, but never allow an older held value to be manually
        # applied after a newer unreadable image.
        if self.held:
            self.held=HeldReading(self.held.pair,self.held.reason,False)


def event_reading_allowed(pair,bar):
    """Added event views require a complete OCR pair supported by the gauge.
    Never estimate exact HP from the color width alone.
    """
    now,cap=pair
    if bar is None or not 50<=cap<=200 or not 0<=now<=cap:return False
    return abs(now/cap-bar)<=(.035 if now==0 else .05)
