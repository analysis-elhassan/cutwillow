import base64, os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__)); root = os.path.dirname(here); os.chdir(here); os.rename("fonts", "use"); os.makedirs("out", exist_ok=True)
os.environ["FF"] = os.path.join(root, "cutwillow", "ffmpeg", "ffmpeg.exe"); os.environ["BG"] = os.path.join(root, "cutwillow", "sample", "1.mp4")
from draw import *
for p, L, more in (("", SAY, {}), ("ar_", AR, {"font": "CW Cairo"})):
    for i, (n, s) in enumerate(STYLES.items()):
        v = film(p + n.replace(" ", "_"), L, {**s, **(more if n != "Plain" else {})}); subprocess.run([FF, "-v", "error", "-y", "-ss", "1.75", "-i", v, "-frames:v", "1", "-vf", "scale=480:-1", f"{p}{i}.png"], check=True)
    subprocess.run([FF, "-v", "error", "-y", "-i", f"{p}%d.png", "-vf", "tile=3x2", "-frames:v", "1", "-q:v", "5", p + "s.jpg"], check=True)
    print(f"@@{p}s " + base64.b64encode(open(p + "s.jpg", "rb").read()).decode(), flush=True)
