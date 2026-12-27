"""UTL Energy Overlay — Windows always-on-top, passive screen OCR."""
from __future__ import annotations

import csv
import base64
import io
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog
import traceback

from PIL import Image, ImageGrab
from energy_core import CapAwareCounter, EnergyOCR, find_tesseract
from fast_capture import CaptureState, FastCapture, HomeGate, crop_absolute
from turn_tracker import turn_mask
from small_moves import SmallMoves
from transition import TransitionCheck, RecentDelta
from energy_safety import SafetyGate, bar_rect_valid, estimate_bar, event_reading_allowed
from energy_settle import EnergySettler, VALID_DELAYS

from runtime import FROZEN, data_dir, VERSION
from selector_hint import SelectorHint, monitor_rect
HERE = data_dir()
CONFIG = HERE / "settings.json"
LOG = HERE / "energy_log.csv"
BG, FG, YELLOW, MUTED, RED = "#17191b", "#f2f2ed", "#ffe13a", "#aaaead", "#ff7474"
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"

def screen_allowed():
    if not MAC:return True
    core = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    core.CGPreflightScreenCaptureAccess.restype=ctypes.c_bool
    core.CGRequestScreenCaptureAccess.restype=ctypes.c_bool
    return core.CGPreflightScreenCaptureAccess() or core.CGRequestScreenCaptureAccess()

if WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass

    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    set_style = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    get_style.argtypes = [wintypes.HWND, ctypes.c_int]
    get_style.restype = ctypes.c_ssize_t
    set_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_style.restype = ctypes.c_ssize_t
    user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.BYTE, wintypes.DWORD]


def native_handle(widget):
    return user32.GetAncestor(widget.winfo_id(), 2) or widget.winfo_id()


def set_pos(widget, x, y, w, h, *, top=True):
    widget.geometry(f"{w}x{h}")
    widget.update_idletasks()
    if WINDOWS:
        user32.SetWindowPos(native_handle(widget), -1 if top else 0, x, y, w, h, 0x0010 | 0x0040)
    else:
        widget.geometry(f"{w}x{h}{x:+}{y:+}")


def virtual_bounds(root):
    if WINDOWS:
        return tuple(user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    return (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())


def window_at(x, y):
    if not WINDOWS:
        return None
    h = user32.WindowFromPoint(wintypes.POINT(x, y))
    return user32.GetAncestor(h, 2) if h else None


def window_rect(hwnd):
    if not WINDOWS or not hwnd or not user32.IsWindow(hwnd):
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def window_title(hwnd):
    if not WINDOWS or not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def intersects(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def rect_valid(rect):
    return isinstance(rect, (list, tuple)) and len(rect) == 4 and all(isinstance(v, int) for v in rect) and 24 <= rect[2]-rect[0] <= 600 and 9 <= rect[3]-rect[1] <= 200


def load_settings():
    try:
        val = json.loads(CONFIG.read_text(encoding="utf-8"))
        return val if isinstance(val, dict) else {}
    except (OSError, ValueError):
        return {}


class Outline:
    """Four narrow topmost strips; the entire ROI interior remains clickable."""
    def __init__(self, root):
        self.root = root
        self.windows = []
        self.rect = None
        for _ in range(4):
            t = tk.Toplevel(root, bg=YELLOW)
            t.withdraw()
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            self.windows.append(t)

    def hide(self):
        for t in self.windows:
            t.withdraw()

    def show(self, rect):
        if MAC or not rect:
            self.hide()
            return
        self.rect = rect
        x1,y1,x2,y2 = rect
        w,h = x2-x1,y2-y1
        # 2 px gap: the capture never includes the yellow frame.
        strips = [(x1-4,y1-4,w+8,2), (x1-4,y2+2,w+8,2),
                  (x1-4,y1-2,2,h+4), (x2+2,y1-2,2,h+4)]
        for t,(x,y,sw,sh) in zip(self.windows,strips):
            t.geometry(f"{sw}x{sh}")
            t.update_idletasks()
            if WINDOWS:
                hwnd = native_handle(t)
                style = get_style(hwnd, -20)
                # Transparent input + layered alpha + no activation + toolwindow.
                set_style(hwnd, -20, style | 0x20 | 0x80000 | 0x08000000 | 0x80)
                user32.SetLayeredWindowAttributes(hwnd, 0, 255, 0x2)
            t.deiconify()
            set_pos(t,x,y,sw,sh)
            t.attributes("-topmost", True)


def marker_valid(rect):
    return isinstance(rect,(list,tuple)) and len(rect)==4 and all(isinstance(v,int) for v in rect) and 20<=rect[2]-rect[0]<=240 and 12<=rect[3]-rect[1]<=140


def capture_guard(state):
    if not WINDOWS:
        return True
    if not user32.IsWindow(state.target) or user32.IsIconic(state.target) or not user32.IsWindowVisible(state.target):
        return False
    if window_rect(state.target)!=state.window:
        return False
    for a,b,c,d in (state.roi,state.anchor):
        if any(window_at(px,py)!=state.target for px,py in [((a+c)//2,(b+d)//2),(a+1,b+1),(c-2,d-2)]):
            return False
    return True


def turn_guard(state):
    if not WINDOWS or state.turn is None:return True
    a,b,c,d=state.turn
    return all(window_at(px,py)==state.target for px,py in [((a+c)//2,(b+d)//2),(a+1,b+1),(c-2,d-2)])


def bar_guard(state):
    if not WINDOWS or state.bar is None:return True
    a,b,c,d=state.bar
    return all(window_at(px,py)==state.target for px,py in [((a+c)//2,(b+d)//2),(a+1,b+1),(c-2,d-2)])

def event_guard(state):
    if not WINDOWS or state.event_anchor is None:return True
    a,b,c,d=state.event_anchor
    return all(window_at(px,py)==state.target for px,py in [((a+c)//2,(b+d)//2),(a+1,b+1),(c-2,d-2)])


class App:
    def __init__(self,root,ocr):
        self.root=root
        self.cfg=load_settings()
        self.counter=CapAwareCounter(1) # image gate + repeated pixels + two OCR variants
        self.safety=SafetyGate()
        self.transitions=bool(self.cfg.get('transitions',True))
        self.extra=TransitionCheck()
        self.recent_delta=RecentDelta()
        self.small=SmallMoves()
        self.settler=EnergySettler(self.cfg.get("settle_ms",50) if self.cfg.get("settle_schema")==2 else 50)
        self.last_bar=None
        self.pipeline=FastCapture(ocr,capture_guard,turn_guard=turn_guard,bar_guard=bar_guard,event_guard=event_guard)
        self.log_enabled=False
        self.frame_loss_total=0
        self.latency_ms=None
        self.last_spent=None
        self.last_recovered=None
        self.running=False
        self.epoch=0
        self.rect=tuple(self.cfg["roi"]) if rect_valid(self.cfg.get("roi")) else None
        self.anchor=tuple(self.cfg["anchor_roi"]) if marker_valid(self.cfg.get("anchor_roi")) else None
        self.turn_roi=tuple(self.cfg["turn_roi"]) if marker_valid(self.cfg.get("turn_roi")) else None
        self.bar_roi=tuple(self.cfg["bar_roi"]) if bar_rect_valid(self.cfg.get("bar_roi")) else None
        self.turn_revision=0
        self.turn_count=None
        self.gate=None
        if self.rect and self.anchor and self.cfg.get("anchor_png"):
            try:
                image=Image.open(io.BytesIO(base64.b64decode(self.cfg["anchor_png"]))).convert("RGB")
                if image.size==(self.anchor[2]-self.anchor[0],self.anchor[3]-self.anchor[1]):
                    self.gate=HomeGate(image)
            except Exception:
                pass
        if self.gate is None:self.anchor=None
        self.event_anchor=tuple(self.cfg["event_roi"]) if marker_valid(self.cfg.get("event_roi")) else None
        self.event_gate=None
        if self.event_anchor and self.cfg.get("event_png"):
            try:
                event_image=Image.open(io.BytesIO(base64.b64decode(self.cfg["event_png"]))).convert("RGB")
                if event_image.size==(self.event_anchor[2]-self.event_anchor[0],self.event_anchor[3]-self.event_anchor[1]):
                    self.event_gate=HomeGate(event_image,allow_glyph=False)
            except Exception:pass
        if self.event_gate is None:self.event_anchor=None
        self.target=None
        self.target_rect=None
        self.saved_title=str(self.cfg.get("title",""))
        # v0.2 config used a fixed 100 by default. Migrate old settings to
        # auto rather than silently retaining that restrictive filter.
        cap=self.cfg.get("manual_max") if self.cfg.get("max_mode")=="manual" else None
        self.manual_max=cap if isinstance(cap,int) and 50<=cap<=200 else None
        self.selecting=False
        self.closed=False
        self.failures=0
        self.last_raw=""
        self.last_recent="—"
        self.folded=False
        self.mini=False
        self.hotkeys={0x77:False,0x78:False}
        self.outline=Outline(root)
        self._build()
        self._restore_position()
        if self.rect and self._onscreen(self.rect):
            self.show_outline()
            self.status("저장 영역 · 시작" if self.gate else "메인 육성 화면에서 홈 기준을 등록하세요")
        else:
            self.rect=None
            self.anchor=None
            self.gate=None
            self.turn_roi=None
            self.bar_roi=None
            self.event_anchor=None
            self.event_gate=None
        root.after(25,self.tick)

    def btn(self,parent,label,cmd,width=None,primary=False):
        if MAC:
            return tk.Button(parent,text=label,command=cmd,width=width,font=("Apple SD Gothic Neo",11),fg="#17191b",padx=1,pady=1)
        return tk.Button(parent,text=label,command=cmd,width=width,font=("맑은 고딕",9,"bold" if primary else "normal"),bg=YELLOW if primary else "#303331",fg=BG if primary else FG,activebackground="#ffe98a" if primary else "#454941",activeforeground=BG if primary else FG,bd=0,relief="flat",cursor="hand2",padx=4,pady=3)

    def _build(self):
        r=self.root
        r.title(f"UTL Energy Overlay v{VERSION}")
        r.configure(bg=YELLOW)
        r.overrideredirect(True)
        r.attributes("-topmost",True)
        r.protocol("WM_DELETE_WINDOW",self.close)
        self.panel=tk.Frame(r,bg=BG,padx=9,pady=7)
        self.panel.pack(fill="both",expand=True,padx=2,pady=2)
        header=tk.Frame(self.panel,bg=BG)
        header.pack(fill="x")
        self.title=tk.Label(header,text=f"UTL · 체력 추적 {VERSION}",font=("맑은 고딕",10,"bold"),bg=BG,fg=YELLOW,anchor="w",cursor="fleur")
        self.title.pack(side="left",fill="x",expand=True)
        for widget in [header,self.title]:
            widget.bind("<ButtonPress-1>",self.drag_start)
            widget.bind("<B1-Motion>",self.drag_move)
            widget.bind("<ButtonRelease-1>",lambda e:self.save())
        self.btn(header,"×",self.close,width=2).pack(side="right",padx=(2,0))
        self.mini_btn=self.btn(header,"−",self.toggle_mini,width=2)
        self.mini_btn.pack(side="right",padx=(2,0))
        self.fold_btn=self.btn(header,"▴",self.toggle_fold,width=2)
        self.fold_btn.pack(side="right",padx=(2,0))
        self.summary=tk.Frame(self.panel,bg=BG)
        tk.Label(self.summary,text="누적 체력 소모량",font=("맑은 고딕",10),bg=BG,fg=FG).pack(pady=(8,0))
        self.total_label=tk.Label(self.summary,text="0",font=("Segoe UI",36,"bold"),fg=YELLOW,bg=BG)
        self.total_label.pack()
        self.current_label=tk.Label(self.summary,text="",font=("맑은 고딕",10),bg=BG,fg=FG)
        self.current_label.pack(pady=(0,2))
        self.delta_label=tk.Label(self.summary,text="최근 소모 —  ·  회복 —",font=("맑은 고딕",9),bg=BG,fg=FG)
        self.delta_label.pack(pady=(0,2))
        self.turn_label=tk.Label(self.summary,text="턴: 미등록",font=("맑은 고딕",9),bg=BG,fg=MUTED)
        self.turn_label.pack(pady=(0,5))
        self.short_status=tk.Label(self.summary,text="추적 대기",font=("맑은 고딕",9),bg=BG,fg=MUTED,anchor="w")
        self.short_status.pack(fill="x",pady=(0,6))
        self.reset_btn=self.btn(self.summary,"초회복 · 초기화",self.reset,primary=True)
        self.reset_btn.pack(fill="x",ipady=4)
        self.summary.pack(fill="x")
        self.controls=tk.Frame(self.panel,bg=BG)
        row=tk.Frame(self.controls,bg=BG)
        row.pack(fill="x",pady=(5,0))
        self.run_btn=self.btn(row,"시작",self.toggle)
        self.run_btn.pack(side="left",fill="x",expand=True,padx=(0,3))
        self.btn(row,"영역 지정",lambda:self.select("energy")).pack(side="left",fill="x",expand=True,padx=(3,0))
        row=tk.Frame(self.controls,bg=BG)
        row.pack(fill="x",pady=(4,0))
        self.btn(row,"홈 기준 등록",lambda:self.select("home")).pack(side="left",fill="x",expand=True,padx=(0,3))
        self.btn(row,"보정",self.adjust).pack(side="left",fill="x",expand=True,padx=(3,0))
        row=tk.Frame(self.controls,bg=BG)
        row.pack(fill="x",pady=(4,0))
        self.max_btn=self.btn(row,"최대 체력: 자동",self.set_max)
        self.max_btn.pack(side="left",fill="x",expand=True,padx=(0,3))
        self.btn(row,"OCR 진단 저장",self.save_diagnostic).pack(side="left",fill="x",expand=True,padx=(3,0))
        row=tk.Frame(self.controls,bg=BG)
        row.pack(fill="x",pady=(4,0))
        self.turn_btn=self.btn(row,"턴 영역 등록",lambda:self.select("turn"))
        self.turn_btn.pack(side="left",fill="x",expand=True,padx=(0,3))
        self.settle_btn=self.btn(row,f"안정화 {self.settler.delay_ms}ms",self.cycle_settle)
        self.settle_btn.pack(side="left",fill="x",expand=True,padx=(3,0))
        row=tk.Frame(self.controls,bg=BG)
        row.pack(fill="x",pady=(4,0))
        self.bar_btn=self.btn(row,"체력바 검증 등록",lambda:self.select("bar"))
        self.bar_btn.pack(side="left",fill="x",expand=True,padx=(0,3))
        self.confirm_btn=self.btn(row,"보류값 적용",self.confirm_held)
        self.confirm_btn.pack(side="left",fill="x",expand=True,padx=(3,0))
        row=tk.Frame(self.controls,bg=BG)
        row.pack(fill="x",pady=(4,0))
        self.event_btn=self.btn(row,"이벤트 기준 등록",lambda:self.select("event"))
        self.event_btn.pack(side="left",fill="x",expand=True,padx=(0,3))
        self.event_clear_btn=self.btn(row,"이벤트 해제",self.clear_event)
        self.event_clear_btn.pack(side="left",fill="x",expand=True,padx=(3,0))
        self.fallback_btn=self.btn(self.controls,"전환 보조 판독",self.toggle_transition)
        self.fallback_btn.pack(fill="x",pady=(4,0))
        self.bar_label=tk.Label(self.controls,text="바 검증: 미등록",font=("맑은 고딕",9),fg=MUTED,bg=BG,anchor="w")
        self.bar_label.pack(fill="x",pady=(4,0))
        self.status_label=tk.Label(self.controls,text="메인 화면에서 영역을 지정하세요",font=("맑은 고딕",9),fg=MUTED,bg=BG,anchor="w",wraplength=246,justify="left",height=2)
        self.status_label.pack(fill="x",pady=(7,0))
        self.read_label=tk.Label(self.controls,text="OCR —",font=("Segoe UI",8),fg=MUTED,bg=BG,anchor="w",wraplength=246,justify="left",height=2)
        self.read_label.pack(fill="x")
        tk.Label(self.controls,text=("주 화면 고정 영역 · 창 이동 시 재지정" if MAC else "Ctrl+Shift+F8 접기  ·  Ctrl+Shift+F9 미니"),font=("맑은 고딕",8),fg=MUTED,bg=BG).pack(anchor="w")
        self.controls.pack(fill="x")
        self.w=286
        r.update_idletasks()
        self.w=max(self.w,r.winfo_reqwidth())
        self.h=r.winfo_reqheight()
        r.geometry(f"{self.w}x{self.h}")
        self.refresh()

    @property
    def maximum(self):
        return self.manual_max if self.manual_max is not None else self.counter.observed_max

    def refresh(self):
        last="—" if self.counter.last is None else str(self.counter.last)
        self.total_label.configure(text=str(self.counter.total))
        cap="자동" if self.maximum is None else str(self.maximum)
        self.current_label.configure(text=f"현재 {last} / {cap}")
        spent="—" if self.last_spent is None else f"−{self.last_spent}"
        recovered="—" if self.last_recovered is None else f"+{self.last_recovered}"
        self.delta_label.configure(text=f"최근 소모 {spent}  ·  회복 {recovered}")
        self.refresh_turn()
        self.bar_btn.configure(text="체력바 재등록" if self.bar_roi else "체력바 검증 등록")
        self.event_btn.configure(text="이벤트 기준 재등록" if self.event_gate else "이벤트 기준 등록")
        self.event_clear_btn.configure(state="normal" if self.event_gate else "disabled")
        extra_label=("켜짐" if self.bar_roi else "바 등록 필요") if self.transitions else "꺼짐"
        self.fallback_btn.configure(text="전환 보조 판독 · "+extra_label)
        self.refresh_safety()
        self.max_btn.configure(text="최대 체력: 자동" if self.manual_max is None else f"최대 체력: {self.manual_max}")
        if self.mini:
            self.title.configure(text=f"{'●' if self.running else '○'} 소모 {self.counter.total} · 체력 {last}")
        else:
            self.title.configure(text=f"UTL · 체력 추적 {VERSION}")

    def refresh_safety(self):
        held=self.safety.held
        mode=self.pipeline.status[1]
        enabled=self.running and held is not None and held.manual_allowed and mode=="home" and self.pipeline.pending()==0
        self.confirm_btn.configure(state="normal" if enabled else "disabled")
        if held:
            label=f"보류: {held.pair[0]}/{held.pair[1]}  ·  미합산"
            color=RED
        elif self.settler.pending is not None and mode in ("home","event"):
            pair=self.settler.pending.pair
            label=f"안정화: {pair[0]}/{pair[1]} · {self.settler.delay_ms}ms"
            color=YELLOW
        elif self.bar_roi:
            label=f"바 검증: {self.last_bar:.0%}" if self.last_bar is not None else "바 검증: 판독 대기"
            color=MUTED
        else:
            label="바 검증: 미등록 · 큰 감소 차단"
            color=MUTED
        self.bar_label.configure(text=label,fg=color)

    def refresh_turn(self):
        if self.turn_roi is None:
            text="턴: 미등록"
        elif self.turn_count is None:
            text="턴: 기준 화면 대기"
        else:
            text=f"감지한 턴 변화: +{self.turn_count}"
        self.turn_label.configure(text=text)
        self.turn_btn.configure(text="턴 영역 재등록" if self.turn_roi is not None else "턴 영역 등록")

    def resize(self):
        x,y=self.root.winfo_rootx(),self.root.winfo_rooty()
        self.root.update_idletasks()
        self.h=self.root.winfo_reqheight()
        # Keep the expanded width; mini mode is a one-line strip.
        set_pos(self.root,x,y,self.w,self.h)

    def toggle_fold(self):
        if self.mini:
            self.mini=False
            self.summary.pack(fill="x")
            self.mini_btn.configure(text="−")
        self.folded=not self.folded
        if self.folded:self.controls.pack_forget()
        else:self.controls.pack(fill="x")
        self.fold_btn.configure(text="▾" if self.folded else "▴")
        self.refresh()
        self.resize()

    def toggle_mini(self):
        self.mini=not self.mini
        if self.mini:
            self.controls.pack_forget()
            self.summary.pack_forget()
        else:
            self.summary.pack(fill="x")
            if not self.folded:self.controls.pack(fill="x")
        self.mini_btn.configure(text="□" if self.mini else "−")
        self.refresh()
        self.resize()

    def poll_hotkeys(self):
        if not WINDOWS or self.selecting:return
        mod=bool(user32.GetAsyncKeyState(0x11)&0x8000 and user32.GetAsyncKeyState(0x10)&0x8000)
        for vk,action in [(0x77,self.toggle_fold),(0x78,self.toggle_mini)]:
            down=mod and bool(user32.GetAsyncKeyState(vk)&0x8000)
            if down and not self.hotkeys[vk]:action()
            self.hotkeys[vk]=down

    def status(self,s,color=MUTED,short=None):
        self.status_label.configure(text=s,fg=color)
        self.short_status.configure(text=short or s[:29],fg=color)

    def _restore_position(self):
        x0,y0,sw,sh=virtual_bounds(self.root)
        pos=self.cfg.get("panel")
        if isinstance(pos,list) and len(pos)==2 and all(isinstance(v,int) for v in pos):
            x,y=pos
        else:x,y=x0+sw-self.w-35,y0+80
        x=min(max(x,x0),x0+max(0,sw-self.w))
        y=min(max(y,y0),y0+max(0,sh-self.h))
        set_pos(self.root,x,y,self.w,self.h)

    def drag_start(self,e):
        self.drag_offset=(e.x_root-self.root.winfo_rootx(),e.y_root-self.root.winfo_rooty())

    def drag_move(self,e):
        dx,dy=self.drag_offset
        set_pos(self.root,e.x_root-dx,e.y_root-dy,self.w,self.h)

    def _onscreen(self,rect):
        x,y,w,h=virtual_bounds(self.root)
        return x<=rect[0]<rect[2]<=x+w and y<=rect[1]<rect[3]<=y+h

    def show_outline(self):
        # The yellow borders must not cross the gauge pixels: outline the
        # union rather than drawing a second rectangle across the bar.
        if self.rect:
            a,b,c,d=self.rect
            if self.bar_roi:
                e,f,g,h=self.bar_roi
                a,b,c,d=min(a,e),min(b,f),max(c,g),max(d,h)
            self.outline.show((a,b,c,d))

    def save(self):
        try:
            anchor_png=None
            event_png=None
            if self.gate:
                buf=io.BytesIO()
                self.gate.reference.save(buf,format="PNG")
                anchor_png=base64.b64encode(buf.getvalue()).decode("ascii")
            if self.event_gate:
                buf=io.BytesIO()
                self.event_gate.reference.save(buf,format="PNG")
                event_png=base64.b64encode(buf.getvalue()).decode("ascii")
            data={"transitions":self.transitions,"event_roi":self.event_anchor,"event_png":event_png,"settle_schema":2,"roi":self.rect,"anchor_roi":self.anchor,"anchor_png":anchor_png,"turn_roi":self.turn_roi,"bar_roi":self.bar_roi,"settle_ms":self.settler.delay_ms,"max_mode":"auto" if self.manual_max is None else "manual","manual_max":self.manual_max,"panel":[self.root.winfo_rootx(),self.root.winfo_rooty()],"title":self.saved_title}
            CONFIG.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        except OSError:pass

    def invalidate(self):
        self.epoch+=1
        self.frame_loss_total+=self.pipeline.dropped
        self.pipeline.clear()
        self.small.clear()
        self.counter.rebase()
        self.extra.clear()
        self.recent_delta.clear()
        self.safety.clear()
        self.settler.clear()
        self.last_bar=None
        self.failures=0
        self.last_recent="—"
        self.refresh()

    def pause(self,message="일시정지 · 재개 시 기준 재설정"):
        self.commit_endpoints(self.small.finish())
        self.running=False
        self.invalidate()
        self.run_btn.configure(text="시작")
        self.status(message,short="○  일시정지")

    def attach_target(self,fresh=False):
        if not self.rect or not self._onscreen(self.rect):return False
        a,b,c,d=self.rect
        if MAC:
            # macOS uses fixed logical coordinates on the main display.
            self.target=1
            self.target_rect=virtual_bounds(self.root)
            return True
        hwnd=window_at((a+c)//2,(b+d)//2)
        if WINDOWS:
            if not hwnd or hwnd==native_handle(self.root):return False
            title=window_title(hwnd)
            if not fresh and self.saved_title and title!=self.saved_title:return False
            wr=window_rect(hwnd)
            if not wr:return False
            self.target,self.target_rect=hwnd,wr
            self.saved_title=title
        return True

    def publish(self):
        if self.running and self.target and self.target_rect and self.rect and self.anchor and self.gate:
            self.pipeline.set_state(CaptureState(self.epoch,self.rect,self.anchor,self.gate,self.manual_max,self.target,self.target_rect,self.turn_roi,self.turn_revision,self.bar_roi,self.counter.observed_max,self.settler.delay_ms,self.event_anchor,self.event_gate,self.transitions))

    def start(self):
        if not self.rect:
            self.select("energy")
            return
        if self.target is None and not self.attach_target():
            self.status("기존 게임 창을 찾지 못했어요. 영역 재지정",RED)
            return
        if not self.anchor or not self.gate:
            self.select("home")
            return
        self.running=True
        self.invalidate()
        self.run_btn.configure(text="일시정지")
        self.status("메인 육성 화면 대기",YELLOW)
        self.publish()

    def toggle(self):
        if self.running:self.pause()
        else:self.start()

    def select(self,kind):
        if self.selecting:return
        if kind=="event" and (not self.gate or not self.bar_roi):
            messagebox.showinfo("이벤트 기준 등록","먼저 육성 메인 화면에서 체력 숫자, 홈 기준, 체력바 검증을 등록하세요. 이벤트 화면에도 동일 위치의 실제 체력 숫자와 바가 보여야 합니다.",parent=self.root)
            return
        if kind in ("home","turn","bar","event") and not self.rect:
            self.select("energy")
            return
        if kind in ("home","turn","bar","event") and not self.target and not self.attach_target():
            self.select("energy")
            return
        self.pause("영역 지정 중")
        self.selecting=True
        self.root.withdraw()
        self.outline.hide()
        self.root.after(220,lambda:self._show_selector(kind))

    def _show_selector(self,kind):
        x,y,w,h=virtual_bounds(self.root)
        reference=None
        reference_bounds=None
        reference_window=None
        if kind in ("home","turn","bar","event") and self.target_rect and (MAC or window_rect(self.target)==self.target_rect):
            try:
                reference_window=self.target_rect
                l,t,r,bt=reference_window
                reference_bounds=(max(l,x),max(t,y),min(r,x+w),min(bt,y+h))
                if self._onscreen(reference_bounds):
                    reference=ImageGrab.grab(bbox=reference_bounds,all_screens=True,include_layered_windows=True).convert("RGB")
            except Exception:
                pass
        selector=tk.Toplevel(self.root)
        selector.overrideredirect(True)
        selector.attributes("-topmost",True)
        selector.attributes("-alpha",0.32)
        canvas=tk.Canvas(selector,bg="black",highlightthickness=0,cursor="crosshair")
        canvas.pack(fill="both",expand=True)
        if kind!="energy" and self.rect:
            l,t,r,b=self.rect
            point=((l+r)//2,(t+b)//2)
        else:
            point=self.root.winfo_pointerxy()
        monitor=monitor_rect(point,(x,y,x+w,y+h))
        set_pos(selector,x,y,w,h)
        def place_card(panel,left,top,width,height):
            panel.geometry(f"{width}x{height}")
            panel.update_idletasks()
            hwnd=native_handle(panel)
            # WS_EX_TRANSPARENT | LAYERED | NOACTIVATE | TOOLWINDOW.
            set_style(hwnd,-20,get_style(hwnd,-20)|0x20|0x80000|0x08000000|0x80)
            user32.SetLayeredWindowAttributes(hwnd,0,249,0x2)
            panel.deiconify()
            set_pos(panel,left,top,width,height)
        hint=SelectorHint(canvas,kind,(x,y,w,h),monitor,position=place_card if WINDOWS else None)
        selector.focus_force()
        start=[None,None]
        graphic=[None]
        def down(e):
            hint.hide()
            start[:]=[e.x_root,e.y_root]
            if graphic[0] is not None:canvas.delete(graphic[0])
            graphic[0]=canvas.create_rectangle(e.x,e.y,e.x,e.y,outline=YELLOW,width=4)
        def motion(e):
            if start[0] is not None:
                canvas.coords(graphic[0],start[0]-x,start[1]-y,e.x_root-x,e.y_root-y)
        def finish(rect=None):
            selector.destroy()
            def restore():
                self.selecting=False
                if rect is None:
                    self.root.deiconify()
                    if self.rect:self.show_outline()
                    self.status("지정 취소 · 일시정지")
                    return
                if kind=="energy":
                    self.rect=rect
                    self.anchor=None
                    self.gate=None
                    self.turn_roi=None
                    self.bar_roi=None
                    self.event_anchor=None
                    self.event_gate=None
                    self.turn_count=None
                    self.turn_revision+=1
                    self.target=None
                    self.target_rect=None
                    attached=self.attach_target(True)
                    self.root.deiconify()
                    self.save()
                    if attached:
                        self.select("home")
                    else:
                        self.show_outline()
                        self.status("게임 창 인식 실패 · 영역 재지정",RED)
                    return
                try:
                    a,b,c,d=rect
                    if not reference or not reference_bounds or (WINDOWS and window_rect(self.target)!=reference_window):
                        raise ValueError("게임 창 위치가 바뀌었어요. 홈 기준을 다시 지정하세요.")
                    l,t,r,bt=reference_bounds
                    if not(l<=a<c<=r and t<=b<d<=bt) or (kind!="bar" and intersects(rect,self.rect)):
                        raise ValueError("게임 안의 체력바와 다른 고정 UI를 선택하세요.")
                    if WINDOWS and any(window_at(px,py)!=self.target for px,py in [((a+c)//2,(b+d)//2),(a+1,b+1),(c-2,d-2)]):
                        raise ValueError("선택 영역이 게임 창에 있지 않습니다.")
                    fragment=crop_absolute(reference,reference_bounds,rect)
                    if kind=="bar":
                        if self.anchor and intersects(rect,self.anchor):
                            raise ValueError("체력바 내부만 선택하세요.")
                        fraction=estimate_bar(fragment)
                        if fraction is None:
                            raise ValueError("체력바의 색과 회색 구간을 찾지 못했어요. 숫자 위쪽을 얇고 길게 선택하세요.")
                        self.bar_roi=rect
                    elif kind=="event":
                        if intersects(rect,self.bar_roi) or (self.turn_roi and intersects(rect,self.turn_roi)):
                            raise ValueError("이벤트 고정 UI만 선택하세요. 체력바/날짜는 제외하세요.")
                        if estimate_bar(crop_absolute(reference,reference_bounds,self.bar_roi)) is None:
                            raise ValueError("동일 위치에 실제 체력바가 보이는 이벤트 화면에서 등록하세요.")
                        self.event_gate=HomeGate(fragment,allow_glyph=False)
                        self.event_anchor=rect
                    elif kind=="turn":
                        if self.anchor and intersects(rect,self.anchor):
                            raise ValueError("육성 기준 글자와 날짜 글자는 분리해서 선택하세요.")
                        if turn_mask(fragment) is None:
                            raise ValueError("날짜 글자가 선명하지 않습니다. 날짜 전체를 다시 선택하세요.")
                        self.turn_roi=rect
                        self.turn_revision+=1
                        self.turn_count=None
                        self.refresh_turn()
                    else:
                        if self.turn_roi and intersects(rect,self.turn_roi):
                            raise ValueError("기존 날짜 영역과 겹치지 않는 육성 글자를 선택하세요.")
                        gate=HomeGate(fragment)
                        self.anchor,self.gate=rect,gate
                    self.root.deiconify()
                    self.show_outline()
                    self.save()
                    self.start()
                except Exception as exc:
                    self.root.deiconify()
                    if self.rect:self.show_outline()
                    self.status(f"영역 기준 오류: {exc}",RED,short="기준 재등록 필요")
            self.root.after(200,restore)
        def up(e):
            if start[0] is None:return
            rect=(min(start[0],e.x_root),min(start[1],e.y_root),max(start[0],e.x_root),max(start[1],e.y_root))
            if not (rect_valid(rect) if kind=="energy" else bar_rect_valid(rect) if kind=="bar" else marker_valid(rect)):
                if graphic[0] is not None:
                    canvas.delete(graphic[0])
                    graphic[0]=None
                hint.show(retry=True)
                selector.focus_force()
                start[:]=[None,None]
                return
            finish(rect)
        canvas.bind("<ButtonPress-1>",down)
        canvas.bind("<B1-Motion>",motion)
        canvas.bind("<ButtonRelease-1>",up)
        selector.bind("<Escape>",lambda e:finish())

    def reset(self):
        self.counter.reset()
        self.invalidate()
        self.frame_loss_total=0
        self.last_spent=None
        self.last_recovered=None
        self.refresh()
        self.log("reset",None,None,0)
        self.status("초회복 초기화 · 다음 실제 체력부터 집계",YELLOW)
        self.publish()

    def adjust(self):
        was=self.running
        self.pause("보정 중")
        value=simpledialog.askinteger("누적 소모량 보정","올바른 누적 소모량을 입력하세요.",initialvalue=self.counter.total,minvalue=0,maxvalue=999999,parent=self.root)
        if value is not None:
            delta=value-self.counter.total
            self.counter.adjust(value)
            self.frame_loss_total=0
            self.refresh()
            self.log("adjust",None,None,delta)
        if was:self.start()

    def set_max(self):
        was=self.running
        self.pause("최대 체력 설정 중")
        value=simpledialog.askinteger("최대 체력 자동/수동","자동 인식은 0, 특정 최대 체력을 고정하려면 50~200을 입력하세요.",initialvalue=self.manual_max or 0,minvalue=0,maxvalue=200,parent=self.root)
        if value is not None:
            if value==0 or 50<=value<=200:
                self.manual_max=None if value==0 else value
                self.counter.observed_max=None
                self.invalidate()
                self.save()
                self.log("max_mode_changed",None,None,0)
            else:
                messagebox.showwarning("설정 확인","0 또는 50~200을 입력하세요.",parent=self.root)
        if was:self.start()

    def save_diagnostic(self):
        sample=self.pipeline.last_debug
        if sample is None or sample[0]!=self.epoch:
            messagebox.showinfo("OCR 진단","현재 추적 구간에서 저장된 실제 체력 이미지가 없습니다. 홈 화면 판별 상태를 확인하세요.",parent=self.root)
            return
        _,stamp,img,answer=sample
        try:
            # Only this explicitly requested, small user-selected crop is saved.
            img.save(HERE/"ocr_debug.png")
            (HERE/"ocr_debug.txt").write_text(f"captured={stamp.isoformat()}\nresult={answer[0]}\nvariants={answer[1]}\n",encoding="utf-8")
            messagebox.showinfo("OCR 진단",f"{HERE}에 ocr_debug.png와 ocr_debug.txt를 저장했습니다. 체력 숫자 영역만 들어 있습니다.",parent=self.root)
        except OSError as exc:
            messagebox.showerror("OCR 진단",str(exc),parent=self.root)

    def log(self,kind,previous,current,spent,stamp=None):
        if not self.log_enabled:return
        try:
            first=not LOG.exists() or LOG.stat().st_size==0
            with LOG.open("a",encoding="utf-8-sig" if first else "utf-8",newline="") as f:
                writer=csv.writer(f)
                if first:writer.writerow(["timestamp","event","previous_energy","energy","maximum","spent_delta","total_spent"])
                writer.writerow([(stamp or datetime.now()).isoformat(timespec="milliseconds"),kind,previous,current,self.maximum,spent,self.counter.total])
        except OSError:self.status("CSV 기록 실패 · 폴더 쓰기 권한 확인",RED)

    def follow_target(self):
        if not WINDOWS or not self.running:return
        if not self.target or not user32.IsWindow(self.target):
            self.pause("게임 창 종료 · 영역 재지정")
            self.target=None
            return
        if user32.IsIconic(self.target) or not user32.IsWindowVisible(self.target):return
        wr=window_rect(self.target)
        if not wr or not self.target_rect:return
        ox,oy,oright,obottom=self.target_rect
        nx,ny,nright,nbottom=wr
        if (oright-ox,obottom-oy)!=(nright-nx,nbottom-ny):
            self.pause("게임 크기 변경 · 영역 재지정")
            self.target=None
            self.rect=None
            self.anchor=None
            self.turn_roi=None
            self.bar_roi=None
            self.event_anchor=None
            self.event_gate=None
            self.turn_count=None
            self.turn_revision+=1
            self.gate=None
            self.outline.hide()
            self.save()
            return
        if (ox,oy)!=(nx,ny):
            dx,dy=nx-ox,ny-oy
            def move(rect):
                a,b,c,d=rect
                return a+dx,b+dy,c+dx,d+dy
            self.rect=move(self.rect)
            self.anchor=move(self.anchor)
            if self.turn_roi:self.turn_roi=move(self.turn_roi)
            if self.bar_roi:self.bar_roi=move(self.bar_roi)
            if self.event_anchor:self.event_anchor=move(self.event_anchor)
            self.target_rect=wr
            self.show_outline()
            self.save()
            self.publish()

    def commit_endpoints(self,endpoints):
        changed=False
        for pair,stamp in endpoints:
            if self.apply_reading(pair,stamp):
                changed=True
        return changed

    def accept_reading(self,result,stamp,group):
        return self.commit_endpoints(self.small.offer(
            result,self.counter.last,self.counter.observed_max,stamp,group))

    def apply_reading(self,result,stamp=None):
        old_cap=self.counter.observed_max
        change=self.counter.feed_pair(result)
        if self.counter.observed_max!=old_cap:self.publish()
        if not change:return False
        shown=self.recent_delta.add(change,stamp)
        if shown<0:self.last_spent=-shown
        if shown>0:self.last_recovered=shown
        self.last_recent=("상한 변경" if change.kind=="max_changed" else "—" if change.previous is None else (f"−{change.spent}" if change.spent else f"+{change.current-change.previous}"))
        self.log(change.kind,change.previous,change.current,change.spent,stamp)
        return True

    def cycle_settle(self):
        # Change only validation timing, not the confirmed HP or total.
        i=VALID_DELAYS.index(self.settler.delay_ms)
        self.settler.set_delay(VALID_DELAYS[(i+1)%len(VALID_DELAYS)])
        self.settle_btn.configure(text=f"안정화 {self.settler.delay_ms}ms")
        self.save()
        self.publish()

    def toggle_transition(self):
        self.transitions=not self.transitions
        self.extra.clear()
        self.refresh()
        self.save()
        self.publish()

    def clear_event(self):
        self.event_anchor=None
        self.event_gate=None
        self.extra.clear()
        # Discard queued event jobs without changing the confirmed energy
        # or the already accumulated consumption.
        self.epoch+=1
        self.frame_loss_total+=self.pipeline.dropped
        self.pipeline.clear()
        self.safety.clear()
        self.settler.clear()
        self.refresh()
        self.save()
        self.publish()

    def confirm_held(self):
        held=self.safety.held
        if not (self.running and held and held.manual_allowed and self.pipeline.status[1]=="home" and self.pipeline.pending()==0):return
        now,cap=held.pair
        if messagebox.askyesno("보류 판독값 적용",f"실제 육성 화면 체력이 {now}/{cap}임을 직접 확인했나요?\n확인된 경우에만 누적 소모량에 반영합니다.",parent=self.root):
            if self.safety.held==held and self.running and self.pipeline.status[1]=="home":
                self.safety.clear()
                self.settler.clear()
                self.extra.clear()
                self.commit_endpoints(self.small.finish())
                self.apply_reading(held.pair)
                self.refresh()

    def tick(self):
        if self.closed:return
        self.poll_hotkeys()
        changed=False
        # The result belongs to the state AT CAPTURE. Never validate it against
        # the game screen at OCR completion time; this was v0.1's fast-click bug.
        while True:
            try:tag,stamp,result,raw,error,captured_turn,bar,visit,sequence,evidence,captured_view=self.pipeline.results.get_nowait()
            except queue.Empty:break
            if tag!=self.epoch or not self.running:continue
            if error:
                self.pause("OCR 오류 · 설치 및 실행 환경 확인")
                self.status(f"OCR 오류: {str(error)[:100]}",RED)
                break
            self.latency_ms=max(0,round((datetime.now()-stamp).total_seconds()*1000))
            self.last_bar=bar
            self.read_label.configure(text=(f"OCR {result[0]}/{result[1]} ({'바 보조' if evidence=='weak' else '일치'}) · " if result is not None else "OCR 실패 · ")+raw[:100])
            self.last_raw=raw
            if self.commit_endpoints(self.small.expire(stamp)):changed=True
            observed=self.small.observed(self.counter.last)
            group=(visit,captured_view,captured_turn)
            if captured_view=="transition":
                self.safety.clear()
                self.settler.clear()
                self.failures=0
                if self.transitions and self.extra.accept(result,(observed,self.counter.observed_max),bar,evidence,visit,stamp):
                    if self.accept_reading(result,stamp,group):changed=True
                continue
            self.extra.clear()
            if result is None:
                self.failures+=1
                self.safety.failed()
                self.settler.clear()
                self.log("ocr_failed",observed,None,0,stamp)
                continue
            self.failures=0
            if captured_view=="event" and not event_reading_allowed(result,bar):
                self.safety.clear()
                self.settler.clear()
                self.failures+=1
                continue
            if not self.safety.check(result,observed,self.counter.observed_max,bar,stamp,defer_rise=True):
                self.settler.clear()
                continue
            if not self.settler.offer(result,(observed,self.counter.observed_max),stamp,visit,sequence,bar=bar,evidence=evidence,responsive=True):
                continue
            if self.accept_reading(result,stamp,group):
                changed=True
        # Use wall time only when no older OCR captures are waiting.
        if self.running and self.small.pair is not None and not self.pipeline.pending() and self.pipeline.results.empty():
            if self.commit_endpoints(self.small.expire(datetime.now())):changed=True
        revision,count=self.pipeline.turn_status
        if revision==self.turn_revision and count is not None and count!=self.turn_count:
            self.turn_count=count
            self.refresh_turn()
        if changed:self.refresh()
        self.refresh_safety()
        if self.running:
            self.follow_target()
            if self.running:
                fault=self.pipeline.fault
                if fault and fault[0]==self.epoch:
                    self.pause()
                    self.status(fault[1],RED,short="캡처/대기열 오류")
                else:
                    tag,mode=self.pipeline.status
                    pending=self.pipeline.pending()
                    losses=self.frame_loss_total+self.pipeline.dropped
                    engine=getattr(self.pipeline.ocr,"backend","OCR")
                    lag=f" · {self.latency_ms}ms" if self.latency_ms is not None else ""
                    loss_note=f" · 생략 {losses}" if losses else ""
                    suffix=(f" · 대기 {pending}" if pending else "")+loss_note
                    if tag!=self.epoch:
                        self.status("메인 육성 화면 대기"+suffix,MUTED)
                    elif mode=="blocked":
                        self.status("창이 가려져 있어요 · 판독 대기"+suffix,MUTED)
                    elif mode=="transition":
                        self.status("갈색 체력 숫자와 바 교차 확인"+suffix,YELLOW,short="● 전환 보조 판독"+suffix)
                    elif self.safety.held:
                        held=self.safety.held
                        screen_note=" · 미리보기 제외" if mode=="other" else ""
                        self.status(held.reason+screen_note,RED,short=f"⚠ {held.pair[0]}/{held.pair[1]} 보류 · 미합산")
                    elif mode=="other":
                        note=" · 직전 OCR 실패" if self.failures and not pending else ""
                        self.status("훈련 미리보기·다른 화면 제외"+suffix+note,MUTED,short="○  미리보기 제외"+suffix)
                    elif self.failures and not pending:
                        page="이벤트" if mode=="event" else "홈"
                        self.status(f"{page} 화면 · 숫자/바 판독 실패"+loss_note,RED,short=f"{page} · OCR/바 실패")
                    elif self.small.pair is not None:
                        self.status(f"작은 변화 묶는 중 · 후보 {self.small.pair[0]} · 간격 150ms"+suffix,YELLOW,short="● 작은 변화 확인 중"+suffix)
                    elif self.settler.pending:
                        pair=self.settler.pending.pair
                        self.status(f"숫자 안정화 {self.settler.delay_ms}ms · {pair[0]}/{pair[1]} 미합산"+suffix,YELLOW,short=f"● 안정화 {self.settler.delay_ms}ms"+suffix)
                    elif pending:
                        self.status(("이벤트" if mode=="event" else "홈")+" 화면 OK · OCR 처리 중"+suffix,YELLOW,short="●  판독 중"+suffix)
                    else:
                        page="이벤트 체력 추적" if mode=="event" else "실제 체력 추적"
                        self.status(f"● {engine} · {self.pipeline.backend}"+lag+loss_note,YELLOW,short=f"● {page}"+loss_note)
        self.root.after(25,self.tick)

    def close(self):
        self.closed=True
        self.pipeline.close()
        self.save()
        self.root.destroy()


def main():
    root=tk.Tk()
    root.withdraw()
    if MAC and not screen_allowed():
        messagebox.showinfo("화면 기록 권한","시스템 설정에서 화면 기록을 허용한 후 앱을 다시 실행하세요.",parent=root)
        root.destroy()
        return
    if not (WINDOWS or MAC):
        messagebox.showerror("UTL Energy Overlay","Windows 및 macOS용입니다.",parent=root)
        root.destroy()
        return
    executable=find_tesseract()
    if not executable:
        messagebox.showerror("Tesseract 필요","내장 OCR 파일이 없습니다. 공식 배포본을 다시 받아 주세요." if FROZEN else "INSTALL.bat으로 Tesseract OCR을 설치한 후 다시 시작하세요.",parent=root)
        root.destroy()
        return
    app=App(root,EnergyOCR(executable))
    root.deiconify()
    root.mainloop()


if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:
        from smoke_test import check
        check()
        sys.exit(0)
    try:
        main()
    except Exception:
        (HERE/"error.log").write_text(traceback.format_exc(),encoding="utf-8")
        raise
