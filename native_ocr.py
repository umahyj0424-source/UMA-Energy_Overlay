"""Optional Tesseract C API: keep the model loaded for low-latency OCR.

Falls back to the existing command-line engine if the installed Tesseract
distribution does not expose a compatible shared library. No download.
"""
from __future__ import annotations
from runtime import FROZEN
import ctypes as C
import ctypes.util
import os
from pathlib import Path


class NativeOCR:
    def __init__(self, executable):
        os.environ.setdefault("OMP_THREAD_LIMIT","1")
        self.dll_directory=None
        self.handle=None
        self.lib=None
        folder=Path(executable).resolve().parent
        candidates=[]
        explicit=os.environ.get("TESSERACT_DLL")
        if explicit and not FROZEN:candidates.append(explicit)
        if os.name=="nt":
            if hasattr(os,"add_dll_directory"):
                self.dll_directory=os.add_dll_directory(str(folder))
            candidates += [str(p) for p in folder.glob("*tesseract*.dll")]
        if FROZEN and os.name=="posix":
            candidates += [str(p) for p in folder.glob("libtesseract*.dylib")]
        name=None if FROZEN else ctypes.util.find_library("tesseract")
        if name:candidates.append(name)
        if os.name=="nt":
            candidates += [str(folder/n) for n in ("libtesseract-5.dll","libtesseract.dll","tesseract.dll")]
        errors=[]
        for candidate in dict.fromkeys(candidates):
            try:
                lib=C.CDLL(candidate)
                self._bind(lib)
                self.lib=lib
                break
            except (OSError,AttributeError) as exc:
                errors.append(str(exc))
        if self.lib is None:
            self.close()
            raise RuntimeError("Tesseract 공유 라이브러리 미설치")
        try:
            self.handle=self.lib.TessBaseAPICreate()
            if not self.handle:raise RuntimeError("Tesseract handle create failed")
            data=None if FROZEN else os.environ.get("TESSDATA_PREFIX")
            if not data and (folder/"tessdata").is_dir():
                data=str(folder/"tessdata")
            data_arg=os.fsencode(data) if data else None
            if self.lib.TessBaseAPIInit3(self.handle,data_arg,b"eng")!=0:
                raise RuntimeError("Tesseract 영어 모델 초기화 실패")
            self.lib.TessBaseAPISetPageSegMode(self.handle,7)
            if not self.lib.TessBaseAPISetVariable(self.handle,b"tessedit_char_whitelist",b"0123456789/"):
                raise RuntimeError("Tesseract 숫자 제한 초기화 실패")
        except Exception:
            self.close()
            raise

    @staticmethod
    def _bind(lib):
        def bind(name,args,ret):
            f=getattr(lib,name);f.argtypes=args;f.restype=ret
        ptr=C.c_void_p;integer=C.c_int;string=C.c_char_p
        bind("TessBaseAPICreate",[],ptr)
        bind("TessBaseAPIInit3",[ptr,string,string],integer)
        bind("TessBaseAPISetPageSegMode",[ptr,integer],None)
        bind("TessBaseAPISetVariable",[ptr,string,string],integer)
        bind("TessBaseAPISetImage",[ptr,ptr,integer,integer,integer,integer],None)
        bind("TessBaseAPIGetUTF8Text",[ptr],ptr)
        bind("TessDeleteText",[ptr],None)
        bind("TessBaseAPIClear",[ptr],None)
        bind("TessBaseAPIEnd",[ptr],None)
        bind("TessBaseAPIDelete",[ptr],None)

    def read(self,image):
        image=image.convert("L") if image.mode in ("L","1") else image.convert("RGB")
        channels=1 if image.mode=="L" else 3
        raw=C.create_string_buffer(image.tobytes())
        h=self.handle
        self.lib.TessBaseAPISetImage(h,raw,image.width,image.height,channels,image.width*channels)
        result=None
        try:
            result=self.lib.TessBaseAPIGetUTF8Text(h)
            return C.string_at(result).decode("utf-8",errors="replace").strip() if result else ""
        finally:
            if result:self.lib.TessDeleteText(result)
            self.lib.TessBaseAPIClear(h)

    def close(self):
        if self.handle and self.lib:
            self.lib.TessBaseAPIEnd(self.handle)
            self.lib.TessBaseAPIDelete(self.handle)
            self.handle=None
        if self.dll_directory is not None:
            self.dll_directory.close()
            self.dll_directory=None
