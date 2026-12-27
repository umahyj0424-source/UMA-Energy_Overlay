"""Windows x64 build. Run from the project root after installing requirements-build."""
import hashlib
from importlib import metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen
from urllib.error import URLError
from http.client import HTTPException
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime import VERSION
NAME = "UTL-Energy-Overlay"
TARGET = f"{NAME}-{VERSION}-win-x64"
WORK = ROOT / "build" / "vendor"
OUT = ROOT / "release"
OCR = WORK / "ocr"
SETUP = "tesseract-ocr-w64-setup-5.4.0.20240606.exe"
SETUP_URL = "https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/" + SETUP
SETUP_HASH = "c885fff6998e0608ba4bb8ab51436e1c6775c2bafc2559a19b423e18678b60c9"
EXE_HASH = "babb405f4366b480d02cd8ff2bac8d497170f6c1711ce6f3d5d8bf0fb7fa6ed9"
DATA_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/923915d4ced2a7235221788285785a29c4a42d4a/eng.traineddata"
DATA_HASH = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"

def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def download(url, path, sha):
    if path.exists() and digest(path) == sha:
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    urls=[url]
    if url == DATA_URL:
        revision=DATA_URL.split("/")[-2]
        urls.append(f"https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@{revision}/eng.traineddata")
    tmp=path.with_name(path.name+".part")
    for attempt in range(4):
        source=urls[attempt%len(urls)]
        print(f"Fetching {path.name} ({attempt+1}/4)",flush=True)
        try:
            with urlopen(source, timeout=90) as response, tmp.open("wb") as out:
                shutil.copyfileobj(response, out)
            if digest(tmp)!=sha:
                raise ValueError("Checksum mismatch")
            tmp.replace(path)
            return
        except (URLError,HTTPException,TimeoutError,ConnectionError,ValueError) as exc:
            print(f"{source}: {exc}",flush=True)
            if attempt==3:raise
            time.sleep(2**attempt)
        finally:
            tmp.unlink(missing_ok=True)


def run(*args, timeout=600):
    subprocess.run([str(x) for x in args], cwd=ROOT, check=True, timeout=timeout)

def command(name, path):
    found = shutil.which(name)
    if found:
        return found
    if path.is_file():
        return path
    raise RuntimeError(f"Install {name} first")

def collect():
    seven = command("7z", Path(os.environ["ProgramFiles"])/"7-Zip"/"7z.exe")
    installer = WORK / SETUP
    download(SETUP_URL, installer, SETUP_HASH)
    raw = WORK / "raw"
    for folder in [raw, OCR]:
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    run(seven,"x","-y","-o"+str(raw),installer)
    binary = next((p for p in raw.rglob("tesseract.exe") if digest(p)==EXE_HASH), None)
    if not binary:
        raise RuntimeError("Unable to verify extracted Tesseract executable")
    shutil.copy2(binary, OCR/binary.name)
    for file in binary.parent.glob("*.dll"):
        shutil.copy2(file, OCR/file.name)
    if not list(OCR.glob("*tesseract*.dll")):
        raise RuntimeError("Missing native Tesseract engine")
    # Prefer the already authenticated installer payload if it has the exact model.
    model=OCR/"tessdata"/"eng.traineddata"
    bundled=next((p for p in raw.rglob("eng.traineddata") if digest(p)==DATA_HASH),None)
    if bundled:
        model.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(bundled,model)
    download(DATA_URL,model,DATA_HASH)
    notices = OCR / "notices"
    notices.mkdir()
    for file in raw.rglob("*"):
        if file.is_file() and file.name.lower().startswith(("license","copying","copyright","notice","authors")):
            dest = notices/"upstream"/file.relative_to(raw)
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file,dest)
    for lib in ["Pillow","mss"]:
        pkg = metadata.distribution(lib)
        for f in pkg.files or []:
            if ".dist-info" in str(f) and f.name.lower().startswith(("license","copying","notice")):
                dest = notices/lib/f.name
                dest.parent.mkdir(exist_ok=True)
                shutil.copyfile(pkg.locate_file(f),dest)
    for f in (Path(sys.base_prefix)/"LICENSE.txt", Path(sys.base_prefix)/"tcl"/"tcl8.6"/"license.terms",
              Path(sys.base_prefix)/"tcl"/"tk8.6"/"license.terms"):
        if f.exists():
            shutil.copyfile(f,notices/(f.parent.name+"-"+f.name))
    shutil.copyfile(ROOT/"THIRD_PARTY.md",notices/"THIRD_PARTY.md")
    shutil.copyfile(ROOT/"packaging_win"/"Apache-2.0.txt",notices/"Apache-2.0.txt")

def build():
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise RuntimeError("Use 64-bit Windows Python")
    tag = os.getenv("GITHUB_REF","")
    if tag.startswith("refs/tags/") and tag != "refs/tags/v"+VERSION:
        raise RuntimeError("Use the matching release tag v"+VERSION)
    run(sys.executable,"-m","unittest","discover","-s","tests","-v")
    collect()
    OUT.mkdir(exist_ok=True)
    run(sys.executable,"-m","PyInstaller","--onefile","--clean","--noconfirm",
        "--windowed","--noupx","--name",NAME,"--collect-submodules","mss",
        "--add-data",str(OCR)+";ocr","energy_overlay.py")
    exe=OUT/(TARGET+".exe")
    shutil.copyfile(ROOT/"dist"/(NAME+".exe"),exe)
    run(exe,"--self-test",timeout=100)
    shutil.make_archive(str(OUT/"Third-party-notices"),"zip",OCR/"notices")
    assets=[exe, OUT/"Third-party-notices.zip"]
    build_setup(exe,assets)
    (OUT/"SHA256SUMS.txt").write_text("".join(digest(f)+"  "+f.name+"\n" for f in assets),
                                     encoding="ascii",newline="\n")

def build_setup(exe,assets):
    iscc = command("ISCC",Path(os.environ["ProgramFiles(x86)"])/"Inno Setup 6"/"ISCC.exe")
    run(iscc, "/DMyVersion="+VERSION,"/O"+str(OUT),ROOT/"packaging_win"/"setup.iss")
    setup=OUT/(TARGET+"-Setup.exe")
    if not setup.is_file():
        raise RuntimeError("No installer created")
    assets.append(setup)

if __name__=="__main__":
    build()
