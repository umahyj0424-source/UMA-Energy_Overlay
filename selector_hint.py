"""Range selector help. Keep the selection canvas in virtual desktop coordinates."""
import sys
import ctypes
from ctypes import wintypes
import tkinter as tk

HINTS = {
    "energy": ("①  체력 숫자", "현재 체력과 최대 체력 숫자를 함께 드래그하세요."),
    "home": ("②  홈 기준", "왼쪽 위 ‘육성’ 두 글자만 드래그하세요."),
    "bar": ("③  체력바", "숫자 위에서 바 안쪽 전체 폭을 얇게 드래그하세요.\n회색 부분은 포함하고 흰 테두리는 빼세요."),
    "turn": ("턴 영역", "상단 날짜에서 ‘N월 전반’ 또는 ‘N월 후반’만 드래그하세요."),
    "event": ("이벤트 기준", "이벤트 화면에만 있는 고정 제목이나 아이콘을 드래그하세요.\n훈련 화면과 공통 버튼은 제외하세요."),
}

def monitor_rect(point, fallback):
    if sys.platform != "win32":
        return fallback
    class Info(ctypes.Structure):
        _fields_=[("size",wintypes.DWORD),("screen",wintypes.RECT),
                  ("work",wintypes.RECT),("flags",wintypes.DWORD)]
    api=ctypes.WinDLL("user32",use_last_error=True)
    pick=api.MonitorFromPoint
    pick.argtypes=[wintypes.POINT,wintypes.DWORD]
    pick.restype=wintypes.HANDLE
    info=Info()
    info.size=ctypes.sizeof(info)
    read=api.GetMonitorInfoW
    read.argtypes=[wintypes.HANDLE,ctypes.POINTER(Info)]
    read.restype=wintypes.BOOL
    if read(pick(wintypes.POINT(*point),2),ctypes.byref(info)):
        r=info.screen
        return r.left,r.top,r.right,r.bottom
    return fallback

def hint_layout(bounds,monitor):
    x,y,w,h=bounds
    l,t,r,b=monitor
    return (l+r)//2-x,(t+b)//2-y,max(100,min(680,r-l-84))

class SelectorHint:
    def __init__(self,canvas,kind,bounds,monitor,*,position=None):
        self.kind=kind
        self.canvas=canvas
        self.cx,self.cy,self.wrap=hint_layout(bounds,monitor)
        self.panel=None
        self.position=position
        if position is not None:
            # A separate mouse-transparent window stays legible over the dim layer.
            self.panel=tk.Toplevel(canvas.winfo_toplevel(),bg="#ffe13a")
            self.panel.withdraw()
            self.panel.transient(canvas.winfo_toplevel())
            self.panel.overrideredirect(True)
            self.panel.attributes("-topmost",True)
            frame=tk.Frame(self.panel,bg="#17191b",padx=20,pady=14)
            frame.pack(padx=1,pady=1)
            self.labels=[]
            for color,size,weight in [("#ffe13a",14,"bold"),("#ffffff",12,"normal"),("#c6cbd0",10,"normal")]:
                label=tk.Label(frame,bg="#17191b",fg=color,font=("맑은 고딕",size,weight),
                               justify="center",wraplength=self.wrap)
                label.pack(pady=2)
                self.labels.append(label)
            self.absolute=(bounds[0]+self.cx,bounds[1]+self.cy)
        self.show()

    def show(self,retry=False):
        title,body=HINTS[self.kind]
        text=(title,body,"범위 크기를 조정해 다시 드래그하세요  ·  Esc 취소" if retry else "Esc 취소")
        if self.panel is not None:
            for label,value in zip(self.labels,text):
                label.configure(text=value)
            self.panel.update_idletasks()
            w,h=self.panel.winfo_reqwidth(),self.panel.winfo_reqheight()
            x,y=self.absolute
            self.position(self.panel,x-w//2,y-h//2,w,h)
            return
        self.canvas.delete("help")
        self.canvas.create_text(self.cx,self.cy,text="\n".join(text),anchor="center",
            width=self.wrap,justify="center",fill="#ffe13a",tags="help",
            font=("Apple SD Gothic Neo" if sys.platform=="darwin" else "맑은 고딕",15,"bold"))

    def hide(self):
        if self.panel is not None:self.panel.withdraw()
        else:self.canvas.delete("help")
