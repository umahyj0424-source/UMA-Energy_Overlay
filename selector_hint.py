"""Range selector help. Keep the selection canvas in virtual desktop coordinates."""
import sys
import ctypes
from ctypes import wintypes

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
    """Draw on the same canvas that handles the selection, before mapping it."""
    def __init__(self,canvas,kind,bounds,monitor):
        self.kind=kind
        self.canvas=canvas
        self.cx,self.cy,self.wrap=hint_layout(bounds,monitor)
        self.show()

    def show(self,retry=False):
        title,body=HINTS[self.kind]
        footer="범위 크기를 조정해 다시 드래그하세요  ·  Esc 취소" if retry else "드래그로 지정  ·  Esc 취소"
        canvas=self.canvas
        canvas.delete("help")
        family="Apple SD Gothic Neo" if sys.platform=="darwin" else "맑은 고딕"
        card=canvas.create_rectangle(0,0,1,1,fill="#101215",outline="#ffe13a",width=2,tags="help")
        y=0
        for text,color,size in [(title,"#ffe13a",17),(body,"#ffffff",14),(footer,"#ffe13a" if retry else "#eeeeee",11)]:
            item=canvas.create_text(self.cx,y,text=text,anchor="n",justify="center",
                width=self.wrap,fill=color,font=(family,size,"bold"),tags="help")
            y=canvas.bbox(item)[3]+9
        height=y-9
        canvas.coords(card,self.cx-self.wrap//2-18,-16,self.cx+self.wrap//2+18,height+16)
        canvas.move("help",0,self.cy-height//2)

    def hide(self):
        self.canvas.delete("help")
