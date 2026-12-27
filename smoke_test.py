"""Smoke test run from the packaged app, without reading the desktop."""
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from energy_core import EnergyOCR, find_tesseract, parse_energy
from runtime import FROZEN, OCR

def check():
    engine = find_tesseract()
    if not engine or (FROZEN and Path(engine).parent != OCR):
        raise RuntimeError("OCR resources unavailable")
    if FROZEN:
        import tkinter
        import mss
        if os.name=="nt":import mss.windows
        else:import mss.darwin
        root = tkinter.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
    fontfile = (Path(os.environ["WINDIR"]) / "Fonts" / "arialbd.ttf"
                if os.name == "nt" else "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if FROZEN else "DejaVuSans-Bold.ttf")
    try:
        font = ImageFont.truetype(str(fontfile), 56)
    except OSError:
        font = ImageFont.load_default(size=56)
    reader = EnergyOCR(engine)
    try:
        for value in ("56/108","80/100","45/100"):
            im = Image.new("RGB", (270, 94), "white")
            ImageDraw.Draw(im).text((135,47),value,anchor="mm",font=font,fill="black")
            result = reader._read(im)
            if parse_energy(result) == parse_energy(value):
                return
        raise RuntimeError("Synthetic number recognition failed")
    finally:
        reader.close()
