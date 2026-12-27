"""Home-screen gate and buffered screen capture, independent of OCR latency."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
import hashlib
import queue
import threading
import time
from PIL import Image, ImageChops, ImageFilter, ImageStat, ImageGrab
from turn_tracker import TurnTracker
from energy_safety import estimate_bar
from transition import digit_style, glyph_thumbnail, almost_same


def fingerprint(image):
    return hashlib.blake2b(image.tobytes(), digest_size=16).digest()


def edge_image(image):
    gray=image.convert("L").filter(ImageFilter.FIND_EDGES)
    return gray.crop((1,1,gray.width-1,gray.height-1))


def white_glyph_mask(image):
    """Bright glyph interiors; discard long horizontal UI borders.
    This intentionally ignores scenery/transparent title-bar color.
    """
    rgb=image.convert("RGB")
    w,h=rgb.size
    pixels=rgb.get_flattened_data() if hasattr(rgb,"get_flattened_data") else rgb.getdata()
    values=bytearray(255 if min(p)>=175 and max(p)-min(p)<=55 else 0 for p in pixels)
    for y in range(h):
        if values[y*w:(y+1)*w].count(255)>.7*w:
            values[y*w:(y+1)*w]=bytes(w)
    mask=Image.frombytes("L",(w,h),bytes(values))
    size=mask.histogram()[255]
    bbox=mask.getbbox()
    if not bbox or size<max(18,w*h*.025) or size>w*h*.5:
        return None
    if bbox[2]-bbox[0]<8 or bbox[3]-bbox[1]<5:return None
    return mask


def glyph_matches(reference,reference_dilated,candidate):
    # A strict shape match with small pixel-alignment tolerance. Comparing
    # both foreground precision and recall avoids matching a short fragment
    # of a different title such as the training header.
    a=reference.histogram()[255]
    b=candidate.histogram()[255]
    if not a or not b or not .68<=b/a<=1.48:return False
    shifts=sorted(((dx,dy) for dx in range(-2,3) for dy in range(-2,3)),key=lambda p:abs(p[0])+abs(p[1]))
    for dx,dy in shifts:
        shifted=Image.new("L",candidate.size);shifted.paste(candidate,(dx,dy))
        count=shifted.histogram()[255]
        if count<b*.90:continue
        overlap=ImageChops.multiply(reference,shifted).histogram()[255]
        if 2*overlap/(a+count)<.70:continue
        precision=ImageChops.multiply(reference_dilated,shifted).histogram()[255]/count
        recall=ImageChops.multiply(reference,shifted.filter(ImageFilter.MaxFilter(3))).histogram()[255]/a
        if precision>=.87 and recall>=.87:return True
    return False


class HomeGate:
    """User-selected actual-view marker. Main title may use glyph fallback."""
    def __init__(self, reference, allow_glyph=True):
        self.reference=reference.convert("RGB")
        self.size=(min(96, reference.width), min(64, reference.height))
        self.template=self.reference.resize(self.size,Image.Resampling.LANCZOS)
        if min(self.size)<7 or ImageStat.Stat(self.template.convert("L")).stddev[0]<10:
            raise ValueError("특징이 부족한 영역입니다. 고정 버튼 글자와 아이콘을 포함하세요.")
        self.edges=edge_image(self.template)
        self.edge_level=max(8,ImageStat.Stat(self.edges).mean[0])
        self.glyph=white_glyph_mask(self.template) if allow_glyph else None
        self.glyph_dilated=self.glyph.filter(ImageFilter.MaxFilter(3)) if self.glyph is not None else None

    def score(self,crop):
        if crop.size!=self.reference.size:
            return 255.0, 100.0
        test=crop.convert("RGB").resize(self.size,Image.Resampling.LANCZOS)
        color=sum(ImageStat.Stat(ImageChops.difference(test,self.template)).mean)/3
        edge=ImageStat.Stat(ImageChops.difference(edge_image(test),self.edges)).mean[0]/self.edge_level
        return color,edge

    def matches(self,crop):
        color,edge=self.score(crop)
        if color<=15 and edge<=0.55:return True
        if self.glyph is None or crop.size!=self.reference.size:return False
        mask=white_glyph_mask(crop.convert("RGB").resize(self.size,Image.Resampling.LANCZOS))
        return mask is not None and glyph_matches(self.glyph,self.glyph_dilated,mask)


@dataclass(frozen=True)
class Snapshot:
    image: Image.Image
    captured: datetime
    alternates: tuple = ()
    turn: int | None = None
    bar: float | None = None
    visit: int = 0
    sequence: int = 0
    view: str = "home"


class VisitBuffer:
    """Keep a short-lived home frame even when it disappears before OCR.

    Stable identical frames submit early. The latest unsubmitted frame is
    submitted on leaving home; preview/covered frames are never submitted.
    """
    def __init__(self):
        self.clear()

    def clear(self):
        self.last=None
        self.key=None
        self.sent_key=None
        self.streak=0
        self.recent=[]

    def _snapshot(self):
        # A brief home visit may end on a partially faded frame. Keep up to
        # three earlier distinct home frames as OCR fallbacks.
        earlier=tuple(reversed(self.recent[:-1]))
        return Snapshot(self.last.image,self.last.captured,earlier)

    def observe(self, image, captured):
        if image is None:
            out=[]
            if self.last is not None and self.key!=self.sent_key:
                out.append(self._snapshot())
            self.clear()
            return out
        key=fingerprint(image)
        if key!=self.key:
            self.key=key
            self.streak=1
            self.recent.append(Snapshot(image,captured))
            self.recent=self.recent[-4:]
        else:
            self.streak+=1
        self.last=Snapshot(image,captured)
        if self.streak>=2 and self.key!=self.sent_key:
            self.sent_key=key
            snapshot=self._snapshot()
            self.recent=[]
            return [snapshot]
        return []


def energy_signature(image):
    """Fast color-isolated text signature, independent of much background art."""
    rgb=image.convert("RGB")
    pixels=rgb.get_flattened_data() if hasattr(rgb,"get_flattened_data") else rgb.getdata()
    ink=bytes(255 if (r-g>12 and g-b>6 and r-b>24 and r<220) else 0 for r,g,b in pixels)
    ratio=ink.count(255)/len(ink)
    if .012<=ratio<=.35:
        mask=Image.frombytes("L",rgb.size,ink)
        return b"W"+fingerprint(mask)
    return b"R"+fingerprint(rgb)


class LiveFrameBuffer:
    """Emit changed frames immediately; repeat quickly during settling.
    Quiet frames retry at 500ms. Visit IDs exclude preview gaps; emitted
    sequence IDs preserve ordering even if intermediate jobs were dropped.
    Exact duplicate OCR can use its cache.
    """
    def __init__(self):
        self.visit=0
        self.sequence=0
        self.previous=None
        self.clear()

    def clear(self):
        if self.previous is not None:
            self.visit+=1
        self.previous=None
        self.previous_turn=None
        self.last_emitted=None
        self.changed_at=None
        self.quick_repeat=False
        self.regular_emitted=None
        self.thumb=None

    def observe(self,image,captured,turn=None,bar=None,view="home",settle_ms=50):
        if image is None:
            self.clear()
            return []
        key=(energy_signature(image),None if bar is None else round(bar*25),view)
        thumb=glyph_thumbnail(image)
        if self.previous is not None and key[1:]==self.previous[1:] and almost_same(thumb,self.thumb):
            key=self.previous
        same=key==self.previous and turn==self.previous_turn
        if not same:
            self.thumb=thumb
            self.changed_at=captured
            self.quick_repeat=True
        if same and self.last_emitted is not None:
            # A next-frame check supports ordinary changes without
            # postponing the regular stability confirmation.
            fast=(captured-self.changed_at).total_seconds()<=max(.16,settle_ms/1000+.07)
            interval=min(.1,settle_ms/1000) if fast else .5
            if self.quick_repeat and (captured-self.last_emitted).total_seconds()>=.025:
                self.quick_repeat=False
                if (captured-self.regular_emitted).total_seconds()>=interval:
                    self.regular_emitted=captured
            elif (captured-self.regular_emitted).total_seconds()>=interval:
                self.regular_emitted=captured
                self.quick_repeat=False
            else:return []
        else:
            self.regular_emitted=captured
        self.previous=key
        self.previous_turn=turn
        self.last_emitted=captured
        self.sequence+=1
        return [Snapshot(image,captured,turn=turn,bar=bar,visit=self.visit,sequence=self.sequence,view=view)]


@dataclass(frozen=True)
class CaptureState:
    epoch: int
    roi: tuple
    anchor: tuple
    gate: HomeGate
    cap: int | None
    target: int
    window: tuple
    turn: tuple | None = None
    turn_revision: int = 0
    bar: tuple | None = None
    known_cap: int | None = None
    settle_ms: int = 50
    event_anchor: tuple | None = None
    event_gate: HomeGate | None = None
    transitions: bool = True


@dataclass(frozen=True)
class OCRJob:
    epoch: int
    cap: int | None
    snapshot: Snapshot
    known_cap: int | None = None


def union_rect(a,b):
    return min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])


def crop_absolute(image,bounds,rect):
    return image.crop((rect[0]-bounds[0],rect[1]-bounds[1],rect[2]-bounds[0],rect[3]-bounds[1]))


def actual_view(image,bounds,state,has_event,has_bar):
    """Reject colored preview numbers even when the old title is still visible."""
    home=state.gate.matches(crop_absolute(image,bounds,state.anchor))
    event=not home and has_event and state.event_gate.matches(crop_absolute(image,bounds,state.event_anchor))
    fallback=state.transitions and has_bar and state.known_cap is not None
    if not (home or event or fallback):return "other",None
    style=digit_style(crop_absolute(image,bounds,state.roi))
    if style=="preview":return "other",None
    if not home and not event and style!="actual":return "other",None
    bar=estimate_bar(crop_absolute(image,bounds,state.bar)) if has_bar else None
    if home:return "home",bar
    if bar is None:return "other",None
    if event:return "event",bar
    if fallback and style=="actual":return "transition",bar
    return "other",None


class FastCapture:
    """One capture worker and one FIFO OCR worker; neither blocks Tk."""
    def __init__(self,ocr,guard,interval=0.025,turn_guard=None,queue_limit=10,bar_guard=None,event_guard=None):
        self.ocr=ocr
        self.guard=guard
        self.turn_guard=turn_guard or (lambda state: True)
        self.bar_guard=bar_guard or (lambda state: True)
        self.event_guard=event_guard or (lambda state: True)
        self.interval=interval
        self.state=None
        self.status=(None,"idle")
        self.fault=None
        self.backend="Pillow"
        self.jobs=queue.Queue(maxsize=queue_limit)
        self.results=queue.Queue()
        self.stop=threading.Event()
        self.busy=False
        self.last_debug=None
        self.dropped=0
        self.turn_status=(None,None)
        self.capture_thread=threading.Thread(target=self._capture_loop,daemon=True)
        self.ocr_thread=threading.Thread(target=self._ocr_loop,daemon=True)
        self.capture_thread.start()
        self.ocr_thread.start()

    def set_state(self,state):
        self.state=state

    def clear(self):
        self.state=None
        self.fault=None
        self.status=(None,"idle")
        self.last_debug=None
        self.dropped=0
        while True:
            try:self.jobs.get_nowait()
            except queue.Empty:break

    def pending(self):
        return self.jobs.qsize()+int(self.busy)

    def close(self):
        self.stop.set()

    def _emit(self,state,snapshots):
        for snap in snapshots:
            if self.state is None or self.state.epoch!=state.epoch:
                return
            try:
                self.jobs.put_nowait(OCRJob(state.epoch,state.cap,snap,state.known_cap))
            except queue.Full:
                # Prioritize current screen over a multi-second backlog.
                # Report skipped frames as information; the consumer keeps
                # the last confirmed endpoint and counts observed changes.
                try:
                    self.jobs.get_nowait()
                    self.dropped+=1
                except queue.Empty:
                    pass
                try:self.jobs.put_nowait(OCRJob(state.epoch,state.cap,snap,state.known_cap))
                except queue.Full:self.dropped+=1

    def _capture_loop(self):
        screen=None
        try:
            try:
                import mss
                screen=mss.mss()
                self.backend="MSS"
            except Exception:
                screen=None
            buffer=LiveFrameBuffer()
            tracker=TurnTracker()
            turn_revision=None
            epoch=None
            while not self.stop.is_set():
                started=time.monotonic()
                state=self.state
                if state is None:
                    buffer.clear()
                    tracker.observe(None)
                    epoch=None
                    self.stop.wait(self.interval)
                    continue
                if state.turn_revision!=turn_revision:
                    tracker.clear()
                    turn_revision=state.turn_revision
                    self.turn_status=(turn_revision,None)
                if state.epoch!=epoch:
                    buffer.clear()
                    epoch=state.epoch
                if self.fault and self.fault[0]==epoch:
                    self.stop.wait(self.interval)
                    continue
                try:
                    # Validate BEFORE capture, never discard a valid past
                    # screenshot just because the game has changed later.
                    if not self.guard(state):
                        buffer.observe(None,datetime.now())
                        tracker.observe(None)
                        self.status=(epoch,"blocked")
                    else:
                        bounds=union_rect(state.roi,state.anchor)
                        has_turn=state.turn is not None and self.turn_guard(state)
                        if has_turn:bounds=union_rect(bounds,state.turn)
                        has_bar=state.bar is not None and self.bar_guard(state)
                        if has_bar:bounds=union_rect(bounds,state.bar)
                        has_event=(has_bar and state.event_anchor is not None and state.event_gate is not None and self.event_guard(state))
                        if has_event:bounds=union_rect(bounds,state.event_anchor)
                        if screen is not None:
                            try:
                                shot=screen.grab({"left":bounds[0],"top":bounds[1],"width":bounds[2]-bounds[0],"height":bounds[3]-bounds[1]})
                                im=Image.frombytes("RGB",shot.size,shot.rgb)
                            except Exception:
                                screen.close()
                                screen=None
                                self.backend="Pillow"
                                im=ImageGrab.grab(bbox=bounds,all_screens=True,include_layered_windows=True).convert("RGB")
                        else:
                            im=ImageGrab.grab(bbox=bounds,all_screens=True,include_layered_windows=True).convert("RGB")
                        size=(bounds[2]-bounds[0],bounds[3]-bounds[1])
                        if im.size!=size:im=im.resize(size,Image.Resampling.LANCZOS)
                        stamp=datetime.now()
                        view,bar=actual_view(im,bounds,state,has_event,has_bar)
                        turn=tracker.observe(crop_absolute(im,bounds,state.turn) if view=="home" and has_turn else None)
                        if turn is not None:self.turn_status=(turn_revision,turn)
                        self._emit(state,buffer.observe(crop_absolute(im,bounds,state.roi) if view!="other" else None,stamp,turn,bar,view,settle_ms=state.settle_ms))
                        self.status=(epoch,view)
                except Exception as exc:
                    self.fault=(epoch,f"화면 캡처 오류: {exc}")
                self.stop.wait(max(0.005,self.interval-(time.monotonic()-started)))
        finally:
            if screen is not None:
                screen.close()

    def _ocr_loop(self):
        cache={}
        if hasattr(self.ocr,"prepare"):self.ocr.prepare()
        while not self.stop.is_set():
            try:job=self.jobs.get(timeout=0.1)
            except queue.Empty:continue
            state=self.state
            if state is None or state.epoch!=job.epoch:
                continue
            self.busy=True
            try:
                answer=(None,"")
                evidence="none"
                for frame in (job.snapshot,*job.snapshot.alternates):
                    if self.state is None or self.state.epoch!=job.epoch:
                        break
                    key=(job.cap,job.known_cap,frame.bar,frame.image.size,fingerprint(frame.image))
                    if key not in cache:
                        if hasattr(self.ocr,"read_checked"):
                            pair,raw,evidence=self.ocr.read_checked(frame.image,job.cap,frame.bar,job.known_cap)
                            answer=(pair,raw)
                        else:
                            answer=self.ocr.read(frame.image,job.cap)
                            evidence="strong" if answer[0] is not None else "none"
                        if answer[0] is not None:
                            if len(cache)>=256:cache.pop(next(iter(cache)))
                            cache[key]=(answer,evidence)
                    else:
                        answer,evidence=cache[key]
                    if answer[0] is not None:
                        break
                if self.state is not None and self.state.epoch==job.epoch:
                    self.last_debug=(job.epoch,frame.captured,frame.image,answer)
                    self.results.put((job.epoch,frame.captured,*answer,None,frame.turn,frame.bar,frame.visit,frame.sequence,evidence,frame.view))
            except Exception as exc:
                self.results.put((job.epoch,job.snapshot.captured,None,"",str(exc),job.snapshot.turn,job.snapshot.bar,job.snapshot.visit,job.snapshot.sequence,"none",job.snapshot.view))
            finally:
                self.busy=False
        if hasattr(self.ocr,"close"):self.ocr.close()
