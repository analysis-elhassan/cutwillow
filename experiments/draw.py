import subprocess,sys,os,time
from ass import *
FF=os.environ.get("FF","ff/bin/ffmpeg");BG=os.environ.get("BG","/root/work/cutwillow/cutwillow/sample/1.mp4")
def film(name,lines,s,W=1280,H=720,out=None,bg=None):
    open("c.ass","w",encoding="utf-8").write(ass(lines,W,H,s)); out=out or f"out/{name}.mp4"
    t0=time.time();r=subprocess.run([FF,"-v","warning","-y","-stream_loop","-1","-i",bg or BG,"-t","5.2","-an","-vf",f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,format=yuv420p,ass=c.ass:fontsdir=use","-c:v","mpeg4","-q:v","2",out],capture_output=True,text=True)
    print(name,round(time.time()-t0,1),"s",r.stderr[-500:]);return out
if __name__=="__main__":
    os.makedirs("out",exist_ok=True)
    for n,s in STYLES.items():
        film(n.replace(" ","_"),SAY,s)
        film("ar_"+n.replace(" ","_"),AR,{**s,"font":"CW Cairo"})
