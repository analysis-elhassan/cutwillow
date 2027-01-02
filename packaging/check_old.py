"""Does someone with an older public version hear about the new one, and does everything of theirs stay?
On a Windows computer without Cutwillow on it, with Edge and the playwright package:
python packaging/check_old.py <the older version, such as 0.5.3> dist/Cutwillow-Setup.exe <the version in that installer>
GitHub's answer about the newest release is pretended; nothing is published."""
import base64, hashlib, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request
from playwright.sync_api import Error, sync_playwright

old, setup, new = sys.argv[1], os.path.abspath(sys.argv[2]), sys.argv[3]
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "Cutwillow")
data = os.path.join(os.environ["LOCALAPPDATA"], "Cutwillow")      # the real place, as on anyone's computer
size = os.path.getsize(setup)
with open(setup, "rb") as f:
    sha = hashlib.file_digest(f, "sha256").hexdigest()
with open(os.path.join(root, "CHANGELOG.md"), encoding="utf-8") as f:
    latest = json.dumps({"tag_name": "v" + new, "body": f.read(), "assets": [{"name": "Cutwillow-Setup.exe", "size": size, "digest": "sha256:" + sha}]})


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(latest.encode()) if self.path == "/latest" else size))
        self.end_headers()
        if self.path == "/latest":
            return self.wfile.write(latest.encode())
        with open(setup, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)


def run(installer):
    code = subprocess.run([installer, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=400).returncode
    assert code == 0, f"the installer ended with {code}"


def start():
    """Open the app -> its address"""
    session = os.path.join(data, "session.json")
    if os.path.exists(session):
        os.remove(session)
    subprocess.Popen([os.path.join(app, "Cutwillow.exe")])
    end = time.time() + 60
    while time.time() < end:
        try:
            with open(session) as f:
                s = json.load(f)
            address = f"http://127.0.0.1:{s['port']}/?t={s['token']}"
            urllib.request.urlopen(address, timeout=5).close()
            return address
        except (OSError, ValueError, KeyError):
            time.sleep(0.3)
    raise SystemExit("The app didn't start.")


def cli(*args):
    r = subprocess.run([os.path.join(app, "cutwillow-cli.exe"), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def picture(page, name):
    print(f"@@{old}-{name} {base64.b64encode(page.screenshot(type='jpeg', quality=60)).decode()}", flush=True)


def until(page, what, seconds=30):
    """Wait for something in the page. Playwright's own way needs eval, which the page rightly forbids."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            if page.evaluate(what):
                return
        except Error:      # it is just opening again
            pass
        page.wait_for_timeout(300)
    raise SystemExit(f"Waited {seconds} seconds for this, and it didn't happen: {what}")


OPEN = "typeof info !== 'undefined' && !!info?.history"
MINE = "JSON.stringify({ versions: info.history.versions.map(x => [x.number, x.summary, x.prompts, x.sha256]), notes: info.notes.map(n => [n.id, n.text, n.seconds]), name: info.name })"
os.environ["CUTWILLOW_NO_WINDOW"] = "1"      # its window is opened here instead
site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=site.serve_forever, daemon=True).start()
os.environ["CUTWILLOW_TEST_UPDATE"] = str(site.server_address[1])
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, sync_playwright() as play:
    download = os.path.join(d, "old.exe")
    urllib.request.urlretrieve(f"https://github.com/analysis-elhassan/cutwillow/releases/download/v{old}/Cutwillow-Setup.exe", download)
    run(download)
    assert cli("--version").strip() == f"Cutwillow {old}", cli("--version")
    film = os.path.join(d, "My holiday.mp4")
    shutil.copy(os.path.join(root, "cutwillow", "sample", "1.mp4"), film)
    cli("save", film, "--new", "--prompt", "Make a holiday film")
    shutil.copy(os.path.join(root, "cutwillow", "sample", "2.mp4"), film)
    cli("save", film, "--video", "my-holiday", "--prompt", "Make the title bigger", "--summary", "Bigger title")

    page = play.chromium.launch(channel="msedge").new_page(viewport={"width": 1180, "height": 740})
    wrong = []
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.route("https://api.github.com/**", lambda r: r.fulfill(status=200, body=latest, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}))
    address = start() + "&video=" + urllib.parse.quote(film)
    page.goto(address)      # the very first time: the tour
    until(page, OPEN)
    page.wait_for_timeout(3000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)
    page.evaluate("go(1)")
    page.wait_for_timeout(800)
    page.keyboard.press("n")
    page.fill("#noteText", "The sea is too quiet here")
    page.keyboard.press("Control+Enter")
    until(page, "info.notes.length === 1")
    mine = page.evaluate(MINE)
    page.goto(address)      # the next day
    until(page, OPEN)
    page.wait_for_timeout(5000)
    picture(page, "1-old")
    told = page.evaluate("document.querySelector('#news') && !document.querySelector('#news').hidden ? document.querySelector('#news').innerText : null")
    print(f"RESULT {old}: the message is {told!r}")
    first = tuple(map(int, old.split("."))) >= (0, 5, 1)
    assert bool(told) == first and (not told or new in told and " is ready" in told), told
    now = page.get_by_role("button", name="Update now")
    if now.count() and now.is_visible():
        began = time.time()
        now.click()
        page.wait_for_timeout(1500)
        picture(page, "2-update-now")
        until(page, f"typeof updates !== 'undefined' && updates?.version === '{new}'", 300)
        print(f"RESULT {old}: Update now installed {new} and the window came back by itself after {time.time() - began:.0f} seconds")
    else:
        if told:
            page.locator("#newsActs").get_by_role("button", name="Download").click()
            page.wait_for_timeout(1500)
            picture(page, "2-download")
            print(f"RESULT {old}: Download says {page.locator('#news').inner_text()!r}")
        page.goto("about:blank")
        run(setup)      # the person opens the file they downloaded
        page.goto(start() + "&video=" + urllib.parse.quote(film))
    until(page, OPEN, 60)
    page.locator("#newsDialog").wait_for(timeout=15_000)
    page.wait_for_timeout(1000)
    picture(page, "3-new")
    assert f"You have version {new}" in page.locator("#newsDialog").inner_text()
    assert cli("--version").strip() == f"Cutwillow {new}"
    assert page.evaluate(MINE) == mine, (mine, page.evaluate(MINE))
    print(f"RESULT {old}: What's new is shown, and the versions, the note and their words are the same")
    page.get_by_label("Show me My rules").click()
    page.get_by_text("What must stay?").first.wait_for()
    page.wait_for_timeout(1000)
    picture(page, "4-tour")
    page.keyboard.press("Escape")
    page.reload()
    until(page, OPEN)
    page.wait_for_timeout(4000)
    assert not page.locator("#newsDialog").is_visible() and not page.locator("#news").is_visible(), "asked again"
    assert not wrong, wrong
    print(f"RESULT {old}: nothing is shown a second time")
    subprocess.run(["taskkill", "/F", "/IM", "Cutwillow.exe"], capture_output=True)
