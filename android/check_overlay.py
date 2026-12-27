"""Exercise the preview on a fresh CI emulator with no private content."""
import xml.etree.ElementTree as ET
import subprocess as sp, re, time

def sh(*args):
    return sp.check_output(["adb","shell",*map(str,args)],text=True,timeout=20)
def tap(x,y):
    sh("input","tap",x,y)
def screen():
    time.sleep(1)
    for _ in range(5):
        sh("rm","-f","/sdcard/ui.xml")
        msg=sh("uiautomator","dump","/sdcard/ui.xml")
        if 'dumped' not in msg.lower():
            print(msg[:120]);time.sleep(1);continue
        xml=sh('cat','/sdcard/ui.xml')
        if xml.strip().startswith("<?xml"):
            nodes=list(ET.fromstring(xml).iter("node"))
            print([(n.get("text","")[:60],n.get('resource-id','').split('/')[-1],n.get('bounds')) for n in nodes if n.get("text")],flush=True)
            if any(n.get("text") for n in nodes):return nodes
            print(sh("dumpsys","window","|","grep","mCurrentFocus"),flush=True)
            time.sleep(1)
    raise RuntimeError("UI inaccessible")
def click(n):
    x,y,r,b=map(int,re.findall(r"\d+",n.get("bounds")))
    tap((x+r)//2,(y+b)//2)

pkg="dev.utl.energy.preview2"
sh("appops","set",pkg,"SYSTEM_ALERT_WINDOW","allow")
sh("am","start","-W","-n",pkg+"/dev.utl.energy.MainActivity")
for i in range(7):
    nodes=screen()
    wait=next((n for n in nodes if n.get("resource-id","").endswith("/aerr_wait")),None)
    if wait is not None:
        assert any("Launcher" in n.get("text","") or "System UI" in n.get("text","") for n in nodes)
        click(wait);time.sleep(5);continue
    button=next((n for n in nodes if n.get('text')=='영역'),None)
    if button is not None:
        print("PANEL_OK")
        sample=next(n for n in nodes if n.get("content-desc")=="판독 연습")
        l,t,r,b=map(int,re.findall(r"\d+",sample.get("bounds")))
        x=(l+r)//2
        dp=(b-t)/54
        click(button)
        time.sleep(1)
        sh("input","swipe",int(x-56*dp),int(t+20*dp),int(x+56*dp),int(t+53*dp),350)
        time.sleep(.8)
        sh("input","swipe",l+2,int(t+4*dp),r-2,int(t+14*dp),350)
        time.sleep(2)
        for hp,cost in [(80,0),(60,20),(70,20),(50,40)]:
            for trial in range(3):
                found=screen()
                if any(f"소모 {cost}" in n.get("text","") and f"{hp}/100" in n.get("text","") for n in found):break
            else:raise RuntimeError("Missing sample "+str(hp))
            print("ENERGY_OK",hp,cost,flush=True)
            if hp!=50:click(sample)

        click(next(n for n in found if n.get('text')=='종료'))
        time.sleep(1)
        print("SELECTION_AND_STOP_OK")
        break
    nxt=next((n for n in nodes if n.get('resource-id','').endswith(('/permission_allow_button','/button1','/start_button'))
              or n.get('text','').lower() in ('화면 공유 시작','start now','start recording','share screen')),None)
    if nxt is None:
        print(sh("dumpsys","window","|","grep","mCurrentFocus"))
        print(sh("dumpsys","activity","services",pkg)[-1800:])
        print([(n.get("resource-id"),n.get("content-desc")) for n in nodes if n.get("clickable")=="true"])
        raise RuntimeError("Missing action")
    time.sleep(1)
    click(nxt)
else:raise RuntimeError('Panel not found')
