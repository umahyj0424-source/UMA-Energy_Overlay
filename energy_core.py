"""Screen OCR and deterministic counting; no game access beyond pixels."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageOps
from native_ocr import NativeOCR
from runtime import FROZEN, bundled_engine, OCR


def find_tesseract() -> str | None:
    if FROZEN:
        return bundled_engine()
    candidates = [
        os.environ.get("TESSERACT_CMD"),
        shutil.which("tesseract"),
        str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"),
        str(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Tesseract-OCR" / "tesseract.exe"),
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe"),
    ]
    return next((str(p) for p in candidates if p and Path(p).is_file()), None)


def parse_energy(text: str, expected_max: int | None = None) -> tuple[int, int] | None:
    # Require the entire numerator/denominator, not arbitrary digits.
    match = re.fullmatch(r"\s*(\d{1,3})\s*/\s*(\d{2,3})\s*", text)
    if not match:
        return None
    now, maximum = map(int, match.groups())
    if not 50 <= maximum <= 200 or not 0 <= now <= maximum:
        return None
    if expected_max is not None and maximum != expected_max:
        return None
    return now, maximum


def warm_text_mask(roi: Image.Image, scale: int, mode: int) -> Image.Image | None:
    """Extract brown numeral interiors, discarding white outline/gray bar.

    A nearly empty or nearly solid mask is not an OCR candidate. Crop
    white margins so broad selection rectangles don't reduce recognition.
    """
    im=roi.convert("RGB").resize((roi.width*scale,roi.height*scale),Image.Resampling.LANCZOS)
    pixels=im.get_flattened_data() if hasattr(im,"get_flattened_data") else im.getdata()
    if mode==1:
        ink=lambda r,g,b:r-g>12 and g-b>8 and r-b>25 and r<220
    elif mode==3:
        ink=lambda r,g,b:r-g>15 and g-b>6 and r-b>24 and r<245
    else:
        ink=lambda r,g,b:r-g>12 and r-b>24 and r<215
    buf=bytes(0 if ink(r,g,b) else 255 for r,g,b in pixels)
    fraction=buf.count(0)/len(buf)
    if fraction<.006 or fraction>.48:
        return None
    mask=Image.frombytes("L",im.size,buf)
    # Retain the dominant text-height band; removes stray warm pixels above
    # or below the digits, e.g. anti-aliased border, hair or background.
    width,height=im.size
    projection=[buf[y*width:(y+1)*width].count(0) for y in range(height)]
    peak=max(projection)
    rows=[y for y,count in enumerate(projection) if count>=peak*.18]
    groups=[]
    for y in rows:
        if not groups or y-groups[-1][-1]>scale:
            groups.append([y])
        else:
            groups[-1].append(y)
    if groups:
        band=max(groups,key=lambda group:sum(projection[y] for y in group))
        y1,y2=max(0,band[0]-scale),min(height,band[-1]+scale+1)
        mask=mask.crop((0,y1,width,y2))
    bbox=ImageOps.invert(mask).getbbox()
    if not bbox:
        return None
    x1,y1,x2,y2=bbox
    if x2-x1<10*scale or y2-y1<3*scale:
        return None
    return mask.crop(bbox)



class EnergyOCR:
    def __init__(self, executable: str):
        self.executable = executable
        self.native=None
        self.native_attempted=False
        self.backend="준비"
        self.engine_note=""

    def close(self):
        if self.native is not None:
            self.native.close()
            self.native=None

    def prepare(self):
        # Lazy initialization happens once on the OCR worker (not the UI).
        if not self.native_attempted:
            self.native_attempted=True
            try:
                self.native=NativeOCR(self.executable)
                self.backend="Native"
            except Exception as exc:
                self.backend="CLI"
                self.engine_note=str(exc)
        return self.backend

    def _read(self,image: Image.Image) -> str:
        self.prepare()
        if self.native is not None:
            try:
                return self.native.read(image)
            except Exception as exc:
                self.close()
                self.backend="CLI"
                self.engine_note=str(exc)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        result = subprocess.run(
            [self.executable, "stdin", "stdout", "-l", "eng", "--psm", "7",
             "-c", "tessedit_char_whitelist=0123456789/"],
            env={**os.environ,"TESSDATA_PREFIX":str(OCR/"tessdata")} if FROZEN else None,
            input=buf.getvalue(), capture_output=True, timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip() or "OCR 실행 실패")
        return result.stdout.decode("utf-8", errors="replace").strip()

    def read(self, roi: Image.Image, expected_max: int | None = None) -> tuple[tuple[int,int] | None,str]:
        pair,raw,_=self.read_checked(roi,expected_max)
        return pair,raw

    def read_checked(self,roi,expected_max=None,bar=None,known_cap=None):
        """Search both color and contrast families early. If the independent
        bar disagrees, do not stop at two identical wrong OCR variants.
        A lone full pair may be returned as weak only with a known cap and
        close, unambiguous bar support; caller must settle it normally.
        """
        raw=roi.convert("RGB")
        texts=[]
        votes=Counter()

        def plausible(pair):
            if bar is None:return True
            now,cap=pair
            return abs(now/cap-bar)<=(.035 if now==0 else .12)

        def strongly_plausible(pair):
            if bar is None:return True
            now,cap=pair
            return abs(now/cap-bar)<=(.035 if now==0 else .075)

        def best_double(pool):
            if not pool:return None
            best,count=pool.most_common(1)[0]
            runner=max((v for k,v in pool.items() if k!=best),default=0)
            if (count>=2 and runner==0) or (count>=3 and count-runner>=2):
                return best
            return None

        def observe(label,im):
            if im is None:return None
            txt=self._read(ImageOps.expand(im,border=20,fill="white"))
            texts.append(f"{label}:{txt or '—'}")
            val=parse_energy(txt,expected_max)
            if val is not None:votes[val]+=1
            eligible=Counter({k:v for k,v in votes.items() if strongly_plausible(k)})
            return best_double(eligible)

        # Interleave raw and masked variants rather than spending all the
        # time on one preprocessing family before trying alternatives.
        variants=[("색상1",4,1),("색상2",4,6),("원본1",4,"raw"),
                  ("색상3",3,1),("원본2",6,"raw"),("색상4",3,6),
                  ("명암130",5,"gray130"),("원본3",5,"raw"),
                  ("명암100",5,"auto100"),("색상5",5,6),
                  ("색상6",6,3),("색상7",8,6),("색상8",6,1)]
        for label,scale,mode in variants:
            if isinstance(mode,int):
                im=warm_text_mask(raw,scale,mode)
            else:
                im=raw.resize((raw.width*scale,raw.height*scale),Image.Resampling.LANCZOS)
                if mode=="gray130":
                    im=ImageOps.grayscale(im).point(lambda p:255 if p>130 else 0)
                elif mode=="auto100":
                    im=ImageOps.autocontrast(ImageOps.grayscale(im),cutoff=2).point(lambda p:255 if p>100 else 0)
            pair=observe(label,im)
            if pair is not None:
                return pair," | ".join(texts),"strong"

        raw_text=" | ".join(texts)
        cap=expected_max if expected_max is not None else known_cap
        if bar is not None and cap is not None:
            # Avoid inventing a denominator or choosing between competing
            # values. The one observed complete pair has to fit the gauge.
            close=[p for p in votes if p[1]==cap and p[0]>0 and abs(p[0]/p[1]-bar)<=.045]
            if len(close)==1:
                candidate=close[0]
                rivals=[p for p in votes if p!=candidate and plausible(p)
                        and abs(p[0]/p[1]-bar)<=.075]
                if not rivals:
                    return candidate,"바 보조 | "+raw_text,"weak"
        # Keep a clear mismatched two-vote OCR result for the safety gate's
        # rejection and UI diagnostics, but never return it as fast evidence.
        rejected=best_double(votes)
        if rejected is not None and not strongly_plausible(rejected):
            return rejected,("바 오차 | " if plausible(rejected) else "바 불일치 | ")+raw_text,"weak"
        return None,raw_text,"none"


@dataclass(frozen=True)
class Change:
    kind: str
    previous: int | None
    current: int | None
    spent: int
    total: int


class EnergyCounter:
    """Only stable downward changes add to total. Recovery never subtracts."""

    def __init__(self, stable_reads: int = 3):
        if stable_reads < 1:
            raise ValueError("stable_reads must be positive")
        self.stable_reads = stable_reads
        self.total = 0
        self.last: int | None = None
        self.candidate: int | None = None
        self.streak = 0

    def rebase(self) -> None:
        self.last = None
        self.candidate = None
        self.streak = 0

    def reset(self) -> None:
        self.total = 0
        self.rebase()

    def adjust(self, new_total: int) -> None:
        if new_total < 0:
            raise ValueError("total cannot be negative")
        self.total = new_total
        self.rebase()

    def feed(self, value: int | None) -> Change | None:
        if value is None:
            self.candidate = None
            self.streak = 0
            return None
        if self.candidate != value:
            self.candidate = value
            self.streak = 1
        else:
            self.streak += 1
        if self.streak < self.stable_reads or self.last == value:
            return None
        old = self.last
        self.last = value
        if old is None:
            return Change("baseline", None, value, 0, self.total)
        spent = max(0, old - value)
        self.total += spent
        return Change("spent" if spent else "recovered", old, value, spent, self.total)


class CapAwareCounter(EnergyCounter):
    """Track observed denominators separately from a manual OCR filter.

    A change to maximum energy may include a clamp/event; do not guess
    consumption across that boundary. Keep accumulated total and rebase.
    """
    def __init__(self,stable_reads:int=1):
        super().__init__(stable_reads)
        self.observed_max: int | None=None

    def feed_pair(self,pair: tuple[int,int] | None) -> Change | None:
        if pair is None:
            return self.feed(None)
        now,cap=pair
        old_cap=self.observed_max
        old_value=self.last
        if cap!=old_cap:
            self.observed_max=cap
            self.rebase()
            change=self.feed(now)
            if old_cap is not None and old_value is not None:
                return Change("max_changed",old_value,now,0,self.total)
            return change
        return self.feed(now)
