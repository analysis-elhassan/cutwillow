"""Try the built app the way a person and an assistant would: python packaging/check_app.py dist/Cutwillow"""
import json, os, subprocess, sys, tempfile, time, urllib.parse, urllib.request

app = os.path.abspath(sys.argv[1])
window, commands = os.path.join(app, "Cutwillow.exe"), os.path.join(app, "cutwillow-cli.exe")


def cli(*args):
    r = subprocess.run([commands, *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


with tempfile.TemporaryDirectory() as d:
    video = os.path.join(d, "Rev 1.mp4")
    with open(video, "wb") as f:
        f.write(b"one")
    assert "cutwillow-cli.exe" in cli("guide")
    cli("save", video, "--new")
    with open(video, "wb") as f:
        f.write(b"two")
    cli("save", video, "--prompt", "shorter, s'il vous plaît")
    assert "s'il vous plaît" in cli("log", d) and "intact" in cli("verify", d)
    data = os.path.join(d, "data")
    p = subprocess.Popen([window], env={**os.environ, "CUTWILLOW_DATA": data, "CUTWILLOW_NO_WINDOW": "1"})
    try:
        session = os.path.join(data, "session.json")
        end = time.time() + 30
        while not os.path.exists(session) and time.time() < end:
            time.sleep(0.2)
        with open(session) as f:
            s = json.load(f)
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{s['port']}/api/tour?t={s['token']}", data=b"{}"), timeout=30) as r:
            assert os.path.isfile(json.load(r)["video"]), "the sample film for the tour"
        for page, want in (("/", b"Cutwillow"), ("/app.js", b"compare"), ("/icon.svg", b"<svg"), ("/api/open", b'"current": 2')):
            q = urllib.parse.urlencode({"t": s["token"], "path": video})
            with urllib.request.urlopen(f"http://127.0.0.1:{s['port']}{page}?{q}", timeout=10) as r:
                assert want in r.read(), page
    finally:
        p.kill()
        p.wait()
print("The built app works.")
