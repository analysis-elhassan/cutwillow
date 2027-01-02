"""Try the built app the way a person and an assistant would: python packaging/check_app.py dist/Cutwillow"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.parse, urllib.request, wave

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
            film = json.load(r)["video"]
        assert os.path.isfile(film), "the sample film for the tour"
        assert os.path.isfile(os.path.join(app, "_internal", "cutwillow", "ffmpeg", "ffmpeg.exe")), "FFmpeg is in the app"
        found = cli("check", os.path.dirname(film), "river-film", "2")
        assert "change found" in found and "length agrees" in found, "comparing versions said: " + found
        talk, ask = os.path.join(d, "talk", "Talk.mp4"), lambda route, body=None: json.load(urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{s['port']}{route}?" + urllib.parse.urlencode({"t": s["token"], "path": talk}), data=body and json.dumps(body).encode()), timeout=30))
        os.mkdir(os.path.dirname(talk))
        subprocess.run([os.path.join(app, "_internal", "cutwillow", "ffmpeg", "ffmpeg.exe"), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=640x360:r=30", "-f", "lavfi", "-i",
                        "aevalsrc='0.3*sin(2*PI*440*t)*(between(t,0,2)+between(t,5,7))':s=48000", "-t", "7", "-c:v", "mpeg4", talk], check=True)
        cli("save", talk, "--new")
        for route, start in (("/api/silence", None), ("/api/silence/cut", {"cuts": [[2.25, 4.75]], "longer": 1})):
            r, end = ask(route, start), time.time() + 60
            while r["state"] == "working" and time.time() < end:
                time.sleep(0.3)
                r = ask(route)
            assert r["state"] == "done", f"{route} said {r}"
        assert os.path.isfile(r["video"]) and "Silences cut" in cli("log", os.path.dirname(talk)), "cutting a silence"
        rules = [{"kind": "logo", "box": [0.75, 0.65, 0.22, 0.3], "at": 1}, {"kind": "ending", "seconds": 1}, {"kind": "length", "seconds": 5}]      # the test picture's own corner stands in for a logo
        for rule in rules:
            ask("/api/rule/add", {"key": "talk", "number": 1, **rule})
        held = cli("check", os.path.dirname(talk), "talk", "2")
        assert held.count("no problem found") == 3, "My rules said: " + held
        words = os.path.join(d, "said.wav")      # a Windows voice reads a note, and the app writes it down
        subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        "$s.SetOutputToWaveFile($env:SAID, (New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono'))); $s.Speak('Move the caption up a little.'); $s.Dispose()"],
                       env={**os.environ, "SAID": words}, check=True, timeout=60)
        with wave.open(words) as w:
            sound = base64.b64encode(w.readframes(w.getnframes())).decode()
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{s['port']}/api/talk?t={s['token']}", data=json.dumps({"sound": sound}).encode()), timeout=120) as r:
            said = json.load(r)["text"]
        assert "caption" in said.lower(), "the Talk button heard: " + said
        # the same voice in a video: its words are written down and put on the picture
        spoken = os.path.join(d, "spoken", "Spoken.mp4")
        os.mkdir(os.path.dirname(spoken))
        subprocess.run([os.path.join(app, "_internal", "cutwillow", "ffmpeg", "ffmpeg.exe"), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=640x360:r=30", "-i", words, "-af", "adelay=1000,apad=pad_dur=1", "-shortest", "-t", "6", "-c:v", "mpeg4", spoken], check=True)
        talk = spoken

        def wait(route, start=None):
            r, end = ask(route, start), time.time() + 120
            while r["state"] == "working" and time.time() < end:
                time.sleep(0.3)
                r = ask(route)
            assert r["state"] == "done", f"{route} said {r}"
            return r
        lines = wait("/api/captions")["lines"]
        assert "caption" in " ".join(x["text"] for x in lines).lower() and lines[0]["start"] > 0.8, f"the captions heard: {lines}"
        made = wait("/api/captions/add", {"lines": [{k: x[k] for k in ("start", "end", "text", "times")} for x in lines], "language": "en", "style": {"base": "box", "place": "top"}})["video"]
        assert "Captions added" in cli("log", os.path.dirname(spoken)) and "-->" in cli("captions", made), "adding captions"
        for page, want in (("/", b"Cutwillow"), ("/app.js", b"compare"), ("/icon.svg", b"<svg"), ("/api/update", b'"on": true'), ("/api/open", b'"current": 2')):
            q = urllib.parse.urlencode({"t": s["token"], "path": video})
            with urllib.request.urlopen(f"http://127.0.0.1:{s['port']}{page}?{q}", timeout=10) as r:
                assert want in r.read(), page
    finally:
        p.kill()
        p.wait()
print("The built app works.")
