"""Press Update now in an installed copy, the way a person would, with a new installer served from this computer:
python packaging/check_update.py <the installed folder> dist/Cutwillow-Setup.exe"""
import hashlib, http.server, json, os, subprocess, sys, tempfile, threading, time, urllib.request

app, setup = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
window, marker = os.path.join(app, "Cutwillow.exe"), os.path.join(app, "_internal", "old.txt")
with open(setup, "rb") as f:
    sha = hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(f.read()).hexdigest()
latest = json.dumps({"tag_name": "v99.0.0", "assets": [{"name": "Cutwillow-Setup.exe", "size": os.path.getsize(setup), "digest": "sha256:" + sha}]}).encode()


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(latest) if self.path == "/latest" else os.path.getsize(setup)))
        self.end_headers()
        if self.path == "/latest":
            return self.wfile.write(latest)
        with open(setup, "rb") as f:
            while chunk := f.read(1 << 20):
                self.wfile.write(chunk)


def wait(what, seconds, test):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if x := test():
                return x
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.3)
    raise SystemExit(f"Waited {seconds} seconds for this, and it didn't happen: {what}")


def start(data, **env):
    os.makedirs(data)
    p = subprocess.Popen([window], env={**os.environ, "CUTWILLOW_DATA": data, "CUTWILLOW_NO_WINDOW": "1", **env})
    def session():
        with open(os.path.join(data, "session.json")) as f:
            return json.load(f)
    s = wait("the app started", 30, session)
    def ask(path, body=None):
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{s['port']}{path}?t={s['token']}&w=check",
                                                           data=json.dumps(body).encode() if body else None), timeout=20) as r:
            return json.load(r)
    wait("the app answers", 30, lambda: ask("/api/ping"))
    return p, ask


def downloaded(ask):
    ask("/api/update", {"now": "start"})
    return wait("the download ended", 300, lambda: (d := ask("/api/update/progress"))["stage"] != "downloading" and d)


site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=site.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    p, ask = start(os.path.join(d, "real"))      # GitHub itself: the built app can reach it safely
    got = downloaded(ask)
    print("From GitHub:", got)
    assert got["stage"] == "ready" or "newest version" in got["error"], got
    p.kill()
    p.wait()

    data = os.path.join(d, "a folder with spaces")
    with open(marker, "w") as f:
        f.write("This belongs to the older copy.")
    p, ask = start(data, CUTWILLOW_TEST_UPDATE=str(site.server_address[1]))
    got = downloaded(ask)
    assert got["stage"] == "ready", got
    file = os.path.join(data, "update", "Cutwillow-Setup-99.0.0-1.exe")
    assert os.path.isfile(file)
    try:
        open(file + ":Zone.Identifier").close()
        raise SystemExit("The file is marked as coming from the internet, so Windows would ask about it.")
    except FileNotFoundError:
        pass
    began = time.time()
    assert ask("/api/update", {"now": "restart"}) == {"closing": True}
    p.wait(20)
    print(f"The older copy closed after {time.time() - began:.1f} seconds.")
    wait("the new copy answers at the same address", 240, lambda: ask("/api/ping"))
    print(f"The new copy answered after {time.time() - began:.1f} seconds.")
    told = ask("/api/update")["updated"]
    try:
        assert not os.path.exists(marker), "the files weren't replaced"
        assert told == {"to": "99.0.0", "done": False}, told      # the installer being tried isn't really 99.0.0, and the app notices
        assert ask("/api/update")["updated"] is None
    finally:
        subprocess.run(["taskkill", "/F", "/IM", "Cutwillow.exe"], capture_output=True)
        with open(os.path.join(data, "update.log"), encoding="utf-8", errors="replace") as f:
            print("".join(f.readlines()[-15:]))
print("Update now works.")
