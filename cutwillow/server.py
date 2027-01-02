"""The local helper behind the window. It only answers this computer, and only with the secret in the address."""
import base64, json, mimetypes, os, re, secrets, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import APP_NAME, VERSION, captions, check, history, library, notes, project, rules, sample, setup, silence, styles, talk, update
from .files import VIDEO, AppError, data_dir, is_video, probe, read_json, same_path, write_atomic, write_json

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
WHO = {"app": APP_NAME, "version": VERSION, "from": os.path.dirname(os.path.abspath(__file__))}
HOME = os.path.expanduser("~")
PORTS = range(8791, 8811)      # Frame Notes uses 8790, so both can be open
MAX_BODY = 25 * 1024 * 1024
STATIC = {"/app.js": "text/javascript", "/style.css": "text/css", "/icon.svg": "image/svg+xml"}
FONTS = {f"/fonts/{x}.ttf": x for x in styles.FONTS}


def recent(add=None):
    path = os.path.join(data_dir(), "recent.json")
    try:
        items = [p for p in read_json(path) if isinstance(p, str)]
    except (OSError, ValueError, TypeError):
        items = []
    if add:
        items = ([add] + [p for p in items if not same_path(p, add)])[:15]
        write_json(path, items)
    return [p for p in items if os.path.isfile(p)]


def find_file(name, size):
    """A dropped file arrives without its folder, so look for its name and size in the usual places."""
    roots = [os.path.dirname(p) for p in recent()]
    roots += [os.path.join(HOME, d) for d in ("Desktop", "Downloads", "Videos", "Documents", "OneDrive", "Pictures")]
    skip, seen, hits = {"node_modules", "venv", "__pycache__"}, set(), []
    for root in roots:
        depth = root.rstrip("\\/").count(os.sep)
        for d, dirs, files in os.walk(root):
            real = os.path.normcase(os.path.realpath(d))
            if real in seen:
                dirs[:] = []
                continue
            seen.add(real)
            dirs[:] = [] if d.count(os.sep) - depth >= 5 else [x for x in dirs if not x.startswith(".") and x not in skip]
            if name in files:
                p = os.path.join(d, name)
                try:
                    if size is None or os.path.getsize(p) == size:
                        hits.append(p)
                except OSError:
                    pass
    return hits


def pick_dialog(initial, folder=False):
    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    start = initial if initial and os.path.isdir(initial) else os.path.join(HOME, "Desktop")
    if folder:
        p = filedialog.askdirectory(parent=root, title=f"{APP_NAME}: choose the project folder", initialdir=start, mustexist=True)
    else:
        p = filedialog.askopenfilename(parent=root, title=f"{APP_NAME}: choose a video", initialdir=start,
                                       filetypes=[("Videos", "*.mp4 *.mov *.m4v *.webm *.mkv *.avi"), ("All files", "*.*")])
    root.destroy()
    return os.path.normpath(p) if p else None


def command():
    """How an AI assistant can call this copy of the app from any folder."""
    if getattr(sys, "frozen", False):
        return f'"{os.path.join(os.path.dirname(sys.executable), "cutwillow-cli.exe")}"'      # the one that can print
    exe = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable, flags=re.I)
    return f'"{exe}" "{os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cutwillow.pyw")}"'


def describe(path):
    """Everything the window shows about one video."""
    path = os.path.normpath(path)
    folder = os.path.dirname(path)
    items = []
    for n in sorted(os.listdir(folder), key=str.lower):
        if VIDEO.search(n):
            found = notes.load(os.path.join(folder, n))[0]
            items.append({"name": n, "path": os.path.join(folder, n), "notes": len(found), "open": sum(not x.get("done") for x in found)})
    mine, damaged = notes.load(path)
    mine_history = history.lookup(path)
    if mine_history:
        past = mine_history["versions"]
        last = {v["file"].lower(): v["number"] for v in past}
        said = history.marks(folder, mine_history["key"])
        for v in past:
            v.update(said.get(v["number"]) or {"mark": None, "why": "", "undo": [], "earlier": []})
            v["edits"] = history.edits(v)      # also for versions saved before places were kept
            v["thumb"] = os.path.isfile(history.thumb_path(folder, v["sha256"]))
            f = os.path.join(folder, v["file"])      # is that file still this version?
            v["live"] = last[v["file"].lower()] == v["number"] and os.path.isfile(f) and history._unchanged(v, f, sure=False)
        try:
            mine_history.update(rules.shown(folder, mine_history["key"], paused=True), rulesDamaged=None)
        except AppError as e:
            mine_history.update(rules=[], fine={}, paused=False, set=None, rulesDamaged=str(e))
        mine_history["notes"] = history.placed_notes(folder, past)
        mine_history["origin"] = history.origin(past)
        mine_history["takenOut"] = [{"number": n, "from": older, "cuts": v.get("cuts"), "base": v.get("base")} for n, older, v in history.taken_out(path)]      # no cuts: it was captions
        mine_history["captioned"] = history.captioned(path)
    try:
        sets = rules.sets()
    except AppError:      # said when the person makes or chooses one
        sets = []
    all_videos = history.videos(folder)
    st = os.stat(path)
    return {"path": path, "sample": sample.inside(path), "name": os.path.basename(path), "folder": folder, "notesFolder": notes.folder(path), "videos": items,
            "notes": mine, "notesDamaged": damaged, "history": mine_history, "sameAs": None if mine_history else history.same_as(path, all_videos), "stamp": f"{st.st_size}-{st.st_mtime_ns}",
            "histories": [{"key": h["key"], "title": h["title"], "latest": len(h["versions"]),
                           "open": history.open_notes(folder, h["versions"], len(h["versions"]))} for h in all_videos],
            "stored": history.stored_bytes(folder), "tools": silence.ready(), "captions": captions.ready(), "ruleSets": sets, "command": command()}


class App(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # on Windows, reuse would let two programs share the port

    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.token = secrets.token_urlsafe(24)
        self.last_seen = time.time() + 90      # time for the window to open
        self.busy = 0
        self.updating = False      # the installer was asked for, and it can't replace files this helper is using
        self.windows = {}      # open windows, and when each was last heard from
        self.busy_lock = threading.Lock()
        self.pick_lock = threading.Lock()
        self.checks = check.Queue()
        self.rules = rules.Queue(self.checks.turn)
        self.posts = 0      # notes, versions and recordings being saved right now
        self.updater = update.Updater()
        self.updated = None      # after an update: {"to": version, "done": whether it is this one}. The window is told once
        self.closing = threading.Event()      # the installer is taking over
        self.stop = threading.Event()
        self.silences, self.captions, self.better = silence.Desk(), captions.Desk(), captions.Better()

    @property
    def port(self):
        return self.server_address[1]

    def patience(self, idle=180, sleeping=12 * 3600):
        """Seconds without a word before the helper stops. Browsers put windows in the background to sleep, and those
        go quiet without being closed. A window that closes says so."""
        for w, seen in list(self.windows.items()):
            if time.time() - seen > sleeping:
                self.windows.pop(w, None)
        return sleeping if self.windows else 10 if self.updating else idle

    def hand_over(self, window):
        """Let the installer replace this copy, unless that would interrupt something."""
        with self.busy_lock:
            if self.closing.is_set():
                raise AppError("The update has already started.")
            writing = any(getattr(getattr(self, x, None), "busy", False) for x in ("silences", "captions"))      # a video
            if self.posts > 1 or self.pick_lock.locked() or writing:      # 1 is this request
                raise AppError("Cutwillow is still busy. Wait for it to finish.")
            self.patience()      # forgets windows that are long gone
            if set(self.windows) - {window}:
                raise AppError("Another Cutwillow window is open. Finish what you're doing there and close it.")
            if update.commands_running():
                raise AppError("Your assistant is using Cutwillow. Wait for it to finish.")
            self.closing.set()
        try:
            self.updater.install(self.port, self.token)
        except AppError:
            self.closing.clear()
            raise

    def url(self, video=None):
        q = {"t": self.token, **({"video": video} if video else {})}
        return f"http://127.0.0.1:{self.port}/?" + urllib.parse.urlencode(q)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.head(code, ctype, len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    def head(self, code, ctype, length, **extra):
        self.send_response(code)
        for k, v in {"Content-Type": ctype, "Content-Length": str(length), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                     "Content-Security-Policy": f"default-src 'self'; connect-src 'self' {update.ASK}; img-src 'self' blob:; frame-ancestors 'none'", **extra}.items():
            self.send_header(k, v)
        self.end_headers()

    def file(self, path, ctype=None):
        size = os.path.getsize(path)
        ctype = ctype or mimetypes.guess_type(path)[0] or "application/octet-stream"
        start, end = 0, size - 1
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
        if m and (m[1] or m[2]):
            if m[1]:
                start, end = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
            else:
                start = max(0, size - int(m[2]))
            if start > end:
                return self.head(416, ctype, 0, **{"Content-Range": f"bytes */{size}"})
            self.head(206, ctype, end - start + 1, **{"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{size}"})
        else:
            self.head(200, ctype, size, **{"Accept-Ranges": "bytes"})
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0 and (chunk := f.read(min(1 << 20, left))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def handle_request_safely(self, run):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        app = self.server
        if (self.headers.get("Host") or "") not in (f"127.0.0.1:{app.port}", f"localhost:{app.port}"):
            return self.reply(403, {"error": "forbidden"})
        if self.command != "POST" and u.path in STATIC:
            return self.file(os.path.join(WEB, u.path[1:]), STATIC[u.path])
        if self.command != "POST" and u.path in FONTS:
            return self.file(styles.font_file(FONTS[u.path]), "font/ttf")
        if not secrets.compare_digest(q.get("t", "").encode(), app.token.encode()):
            return self.reply(403, f"Please open {APP_NAME} from its icon.".encode(), "text/plain")
        app.last_seen = max(app.last_seen, time.time())
        if u.path == "/api/bye":
            app.windows.pop(q.get("w"), None)
            return self.reply(200, {"ok": True})
        if w := q.get("w"):
            app.windows[w[:40]] = time.time()
        posting = self.command == "POST"
        with app.busy_lock:
            if posting and app.closing.is_set():
                return self.reply(400, {"error": "Cutwillow is updating. It opens again in a moment."})
            app.busy += 1
            app.posts += posting
        try:
            run(u.path, q)
        except (ConnectionError, TimeoutError):
            pass
        except AppError as e:
            self.reply(400, {"error": str(e)})
        except PermissionError:
            self.reply(400, {"error": "Windows wouldn't allow that. The folder may be read-only, or the file is open in another program."})
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.reply(400, {"error": f"That didn't work: {e}"})
        finally:
            app.last_seen = max(app.last_seen, time.time())
            with app.busy_lock:
                app.busy -= 1
                app.posts -= posting

    def do_GET(self):
        self.handle_request_safely(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.handle_request_safely(self.post)

    def video(self, q):
        p = q.get("path")
        if not is_video(p) or not os.path.isabs(p):
            raise AppError("That video can't be found.")
        return os.path.normpath(p)

    def noted(self, p):
        """A video with notes. The video itself may be gone; its open notes still count."""
        if p and os.path.isabs(p) and VIDEO.search(p) and (os.path.isfile(p) or notes.exists(p)):
            return os.path.normpath(p)
        raise AppError("Those notes can't be found.")

    def get(self, path, q):
        if path == "/":
            return self.file(os.path.join(WEB, "index.html"), "text/html; charset=utf-8")
        if path == "/api/ping":
            return self.reply(200, WHO)
        if path == "/api/tour":
            return self.reply(200, {"seen": sample.seen(), "shown": sample.shown()})
        if path == "/api/update":
            told, self.server.updated = self.server.updated, None
            return self.reply(200, {**update.state(), "updated": told})
        if path == "/api/update/progress":
            return self.reply(200, self.server.updater.look())
        if path == "/api/talk":
            return self.reply(200, {"ready": talk.ready()})
        if path == "/api/recent":
            return self.reply(200, recent())
        if path == "/api/pick":
            if not self.server.pick_lock.acquire(blocking=False):
                return self.reply(200, {"path": None, "busy": True})
            try:
                p = pick_dialog(q.get("dir"), folder=bool(q.get("folder")))
            finally:
                self.server.pick_lock.release()
            if q.get("folder"):
                return self.reply(200, {"path": p})
            return self.reply(200, {"path": p if is_video(p) else None, "notVideo": bool(p) and not is_video(p)})
        if path == "/api/find":
            hits = find_file(q.get("name", ""), int(q["size"]) if q.get("size", "").isdigit() else None)
            return self.reply(200, {"path": hits[0] if hits else None, "count": len(hits)})
        if path == "/api/open":
            p = self.video(q)
            if not q.get("refresh"):
                if not sample.inside(p):
                    recent(p)
            return self.reply(200, describe(p))
        if path == "/api/library":
            return self.reply(200, [{**x, "blanks": library.blanks(x["text"])} for x in library.items()])
        if path == "/api/project":
            d = project.check_folder(q.get("dir", ""))
            found, left = project.scan(d)
            return self.reply(200, {"folder": d, "files": len(found), "bytes": sum(st.st_size for _, _, st in found),
                                    "leftOut": [{"path": a, "why": b} for a, b in left[:50]], "assistant": setup.is_set_up(d)})
        if path == "/api/probe":
            return self.reply(200, probe(self.video(q)))
        if path == "/api/check":
            return self.reply(200, self.server.checks.ask(os.path.dirname(self.video(q)), q["key"], int(q["n"])))
        if path == "/api/rules/check":
            return self.reply(200, self.server.rules.ask(os.path.dirname(self.video(q)), q["key"], int(q["n"])))
        if path == "/api/silence":
            return self.reply(200, self.server.silences.listen(self.video(q)))
        if path == "/api/silence/cut":
            return self.reply(200, self.server.silences.progress(self.video(q)))
        if path == "/api/captions":
            return self.reply(200, self.server.captions.listen(self.video(q), q.get("language") or "auto"))
        if path == "/api/captions/add":
            return self.reply(200, self.server.captions.progress(self.video(q)))
        if path == "/api/captions/styles":
            return self.reply(200, styles.table())
        if path == "/api/captions/better":
            return self.reply(200, self.server.better.look())
        if path == "/media":
            return self.file(self.video(q))
        if path == "/version":
            folder = os.path.dirname(self.video(q))
            v = history.version(folder, q["key"], int(q["n"]))
            obj = history.object_path(folder, v["sha256"])
            if not os.path.isfile(obj):
                raise AppError("The saved copy of this version is missing.")
            return self.file(obj, mimetypes.guess_type(v["file"])[0] or "video/mp4")
        if path == "/thumb":
            folder = os.path.dirname(self.video(q))
            f = history.thumb_path(folder, history.version(folder, q["key"], int(q["n"]))["sha256"])
            if os.path.isfile(f):
                return self.file(f, "image/jpeg")
        if path == "/still":
            p, name = self.noted(q.get("path")), q.get("file", "")
            f = os.path.join(notes.folder(p), name)
            if re.fullmatch(r'[^\\/:*?"<>|]+\.jpg', name, re.I) and os.path.isfile(f):
                return self.file(f, "image/jpeg")
        self.reply(404, {"error": "not found"})

    def post(self, path, q):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            self.close_connection = True
            return self.reply(413, {"error": "That's too big to save."})
        b = json.loads(self.rfile.read(n) or b"{}")
        if path == "/api/library/add":
            library.add(b.get("name"), b.get("text"), b.get("from"))
            return self.reply(200, {"ok": True})
        if path == "/api/library/remove":
            library.remove(b["id"])
            return self.reply(200, {"ok": True})
        if path == "/api/library/use":
            return self.reply(200, library.use(b["id"], b.get("values"), b.get("title"), command=command()))
        if path == "/api/tour":
            if b.get("shown"):
                sample.show(b["shown"])
                return self.reply(200, {"ok": True})
            if b.get("done"):
                sample.done()
                return self.reply(200, {"ok": True})
            return self.reply(200, {"video": sample.ready()})
        if path == "/api/update":
            if "found" in b:
                return self.reply(200, update.found(b["found"]))
            if "on" in b:
                update.turn(b["on"])
            elif "later" in b:
                update.later(b["later"])
            elif "star" in b:
                update.star(go=bool(b["star"]))
            elif b.get("now") == "restart":
                self.server.hand_over(q.get("w", "")[:40])
                self.reply(200, {"closing": True})
                self.server.stop.set()
                return
            elif "now" in b:
                return self.reply(200, self.server.updater.start() if b["now"] == "start" else self.server.updater.stop())
            elif "get" in b:
                got = update.fetch(notes=b["get"] == "notes")
                self.server.updating = self.server.updating or got["installer"]
                return self.reply(200, got)
            return self.reply(200, update.state())
        if path == "/api/talk":
            return self.reply(200, {"text": talk.write_down(base64.b64decode(b["sound"]))})
        if path == "/api/setup":
            return self.reply(200, {"changed": setup.set_up(b["folder"], command(), remove=bool(b.get("remove")))})
        if path == "/api/captions/better":
            return self.reply(200, self.server.better.start() if b.get("start") else self.server.better.stop())
        p = self.video(q)
        if path == "/api/captions/quit":
            self.server.captions.quit(p, b.get("language") or "auto")
            return self.reply(200, {"ok": True})
        if path == "/api/captions/add":
            return self.reply(200, self.server.captions.start(p, b["lines"], b.get("style"), b.get("language"), b.get("into")))
        if path == "/api/captions/stop":
            return self.reply(200, self.server.captions.stop(p))
        if path == "/api/captions/file":
            return self.reply(200, {"name": os.path.basename(captions.save_file(p, b["lines"]))})
        if path == "/api/silence/cut":
            return self.reply(200, self.server.silences.start(p, b["cuts"], b.get("longer"), b.get("into")))
        if path == "/api/silence/stop":
            return self.reply(200, self.server.silences.stop(p))
        if path == "/api/note/add":
            notes.add(p, b.get("text"), b.get("seconds") or 0, b.get("frame"), b.get("duration"), b.get("drawing"))
        elif path == "/api/note/update":
            notes.update(self.noted(b.get("on") or p), b["id"], b.get("text"), b.get("done"))
        elif path == "/api/note/delete":
            notes.delete(self.noted(b.get("on") or p), b["id"])
        elif path == "/api/rule/add":
            rules.add(os.path.dirname(p), b["key"], b.get("kind"), b.get("number"), b.get("text"), b.get("seconds"), b.get("box"), b.get("at") or 0)
        elif path == "/api/rule/remove":
            rules.remove(os.path.dirname(p), b["key"], b["id"])
        elif path == "/api/rule/pause":
            rules.pause(os.path.dirname(p), b["key"], b["paused"])
        elif path == "/api/rule/set/new":
            rules.new_set(os.path.dirname(p), b["key"], b.get("name"), bool(b.get("copy", True)))
        elif path == "/api/rule/set/use":
            rules.use_set(os.path.dirname(p), b["key"], b.get("id"), b.get("number"))
        elif path == "/api/rule/set/rename":
            rules.rename_set(b["id"], b.get("name"))
        elif path == "/api/rule/set/remove":
            rules.remove_set(b["id"])
        elif path == "/api/rule/fine":
            rules.fine(os.path.dirname(p), b["key"], b["id"], b["number"], bool(b.get("on", True)))
        elif path == "/api/rule/ending":
            rules.keep_ending(os.path.dirname(p), b["key"], b["id"], b["number"])
        elif path == "/api/version/keep":
            history.keep_first(p, b.get("into"))
        elif path == "/api/version/mark":
            history.mark(os.path.dirname(p), b["key"], b["number"], b.get("mark"), b.get("why"), b.get("undo") or [], b.get("earlier") or [])
        elif path == "/api/version/thumb":
            folder, data = os.path.dirname(p), base64.b64decode(b["frame"])
            if not data.startswith(b"\xff\xd8") or len(data) > 200_000:
                raise AppError("That isn't a small picture.")
            write_atomic(history.thumb_path(folder, history.version(folder, b["key"], int(b["number"]))["sha256"]), data)
            return self.reply(200, {"ok": True})
        elif path == "/api/version/save":
            history.save(p, prompts=b.get("prompts") or [], summary=b.get("summary") or "", resolves=b.get("resolves") or [],
                         video=b.get("video"), new=bool(b.get("new")), title=b.get("title"), made_by="You", project=b.get("project"))
        elif path == "/api/version/fork":
            p, _, _ = history.fork(os.path.dirname(p), b["key"], b["number"], title=b.get("title"))
        elif path == "/api/version/rescue":
            return self.reply(200, {"folder": history.rescue(os.path.dirname(p), b["key"], int(b["number"]))})
        elif path == "/api/version/restore":
            p, _ = history.restore(os.path.dirname(p), b["key"], int(b["number"]))
        else:
            return self.reply(404, {"error": "not found"})
        self.reply(200, describe(p))


def open_window(url):
    if os.environ.get("CUTWILLOW_NO_WINDOW"):
        return
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        for exe in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            if base and os.path.exists(os.path.join(base, exe)):
                return subprocess.Popen([os.path.join(base, exe), f"--app={url}", "--window-size=1440,900"])
    exe = shutil.which("google-chrome") or shutil.which("chromium")
    if exe:
        return subprocess.Popen([exe, f"--app={url}"])
    webbrowser.open(url)


def running(session):
    try:
        s = read_json(session)
        url = f"http://127.0.0.1:{int(s['port'])}/"
        with urllib.request.urlopen(f"{url}api/ping?t={s['token']}", timeout=1.5) as r:
            if json.load(r) == WHO:      # another version, or another copy of the app, is not reused
                return url + "?t=" + s["token"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def run(video=None, idle=180):
    session = os.path.join(data_dir(), "session.json")
    if url := running(session):
        return open_window(url + ("&" + urllib.parse.urlencode({"video": video}) if video else ""))
    back = update.resume()      # just updated: the window is waiting at the address the older copy had
    for port in ([back["port"]] if back else []) + list(PORTS):
        try:
            app = App(port)
            break
        except OSError:
            continue
    else:
        app = App(0)
    waiting = bool(back) and app.port == back["port"]
    if back:
        app.updated = {"to": back["to"], "done": back["done"]}
        later = threading.Timer(60, update.clean)      # the installer needs a moment to let go of its own file
        later.daemon = True
        later.start()
    if waiting:
        app.token = back["token"]
    write_atomic(session, json.dumps({"port": app.port, "token": app.token}))
    threading.Thread(target=app.serve_forever, daemon=True).start()
    end = time.time() + 15
    while waiting and not app.windows and time.time() < end:
        time.sleep(0.2)
    if not waiting or not app.windows:
        open_window(app.url(video))
    last = time.time()
    while not app.stop.is_set() and (app.busy or app.silences.busy or app.captions.busy or time.time() - app.last_seen < app.patience(idle)):      # the window checks in every few seconds
        app.stop.wait(5)
        if time.time() - last > 30:      # the computer was asleep: give the window time to check in
            app.last_seen = time.time()
        last = time.time()
    app.shutdown()
