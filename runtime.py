"""Keep settings out of the temporary directory of a frozen executable."""
import os
import sys
from pathlib import Path

VERSION = "0.9.1"
FROZEN = bool(getattr(sys, "frozen", False))
RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
OCR = RESOURCES / "ocr"

def data_dir(frozen=FROZEN):
    if not frozen:
        return Path(__file__).resolve().parent
    if sys.platform == "darwin":
        folder = Path.home() / "Library" / "Application Support" / "UTL-Energy-Overlay"
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    folder = root / "UTL-Energy-Overlay"
    folder.mkdir(parents=True, exist_ok=True)
    return folder

def bundled_engine(folder=OCR):
    exe = folder / ("tesseract" if sys.platform=="darwin" else "tesseract.exe")
    if exe.is_file() and (folder / "tessdata" / "eng.traineddata").is_file():
        return str(exe)
    return None
