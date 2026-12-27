"""Extra evidence for a real number while the page header is animating."""
from PIL import Image, ImageChops

def digit_style(roi):
    """Color of the numerator only. Unknown is never enough for a fallback.
    The chosen rectangle is expected to be centered around the complete pair.
    Avoid top bar and bottom scenery. Blue / orange previews have white rims.
    """
    w,h=roi.size
    if w<24 or h<9:return "unknown"
    band=roi.crop((round(.12*w),round(.25*h),round(.395*w),round(.78*h))).convert("RGB")
    data=band.get_flattened_data() if hasattr(band,"get_flattened_data") else band.getdata()
    ink=blue=orange=white=0
    for r,g,b in data:
        if r>=215 and g>=215 and b>=215:white+=1
        elif 62<=r<204 and 10<r-g<84 and 3<g-b<78 and r-b>=22:ink+=1
        elif b>155 and b-r>54 and g-r>15 and b>g+13:blue+=1
        elif r>=214 and r-g>38 and g-b>26:orange+=1
    area=band.width*band.height
    if white<area*.09:return "unknown"
    if max(blue,orange)>=max(6,area*.09,ink*1.6):return "preview"
    if ink>=max(6,area*.055) and ink>max(blue,orange)*.85:return "actual"
    return "unknown"

def supported_transition(pair,known_cap,bar,evidence):
    if pair is None or not known_cap or bar is None or evidence!="strong":return False
    n,cap=pair
    return cap==known_cap and 0<n<=cap and abs(n/cap-bar)<=.045

def glyph_thumbnail(roi):
    # Small, antialiased mask for suppressing compression noise, not OCR.
    rgb=roi.convert("RGB")
    r,g,b=rgb.split()
    mask=ImageChops.multiply(ImageChops.subtract(r,g).point(lambda x:255 if x>12 else 0),
                             ImageChops.subtract(r,b).point(lambda x:255 if x>24 else 0))
    mask=ImageChops.multiply(mask,r.point(lambda x:255 if x<218 else 0))
    if mask.histogram()[255]<roi.width*roi.height*.015:return None
    return mask.resize((36,12),Image.Resampling.BOX)

def almost_same(a,b):
    if a is None or b is None:return False
    hist=ImageChops.difference(a,b).histogram()
    return sum(i*n for i,n in enumerate(hist))<=36*12*4 and sum(hist[90:])<=7

class TransitionCheck:
    """An unregistered view needs repeated, gauge-backed actual digits.
    Keep this independent of the ordinary home/event stabilization timer.
    """
    def __init__(self):
        self.clear()

    def clear(self):
        self.first=None
        self.key=None
        self.last=None

    def accept(self,pair,confirmed,bar,evidence,visit,stamp):
        previous,cap=confirmed
        if (previous is None or not supported_transition(pair,cap,bar,evidence)
                or abs(pair[0]-previous)<3 or abs(pair[0]-previous)>=min(40,cap*.35)):
            self.clear()
            return False
        key=(pair,confirmed,visit)
        if (key!=self.key or stamp<=self.last or (stamp-self.last).total_seconds()>.22):
            self.key=key
            self.first=self.last=stamp
            return False
        self.last=stamp
        if (stamp-self.first).total_seconds()<.08:return False
        self.clear()
        return True


class RecentDelta:
    """Display an uninterrupted animation as one movement. Totals stay in
    the counter. An opposite sign always starts a separate movement.
    """
    def __init__(self):
        self.clear()

    def clear(self):
        self.when=None
        self.value=0

    def add(self,change,stamp):
        if change.kind not in ("recovered","spent"):
            self.clear()
            return 0
        delta=change.current-change.previous
        if (stamp is not None and self.when is not None
            and 0<=(stamp-self.when).total_seconds()<=.40 and delta*self.value>0):
            self.value+=delta
        else:self.value=delta
        self.when=stamp
        return self.value
