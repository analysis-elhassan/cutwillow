"""What Cutwillow shows from its GitHub page: a new version and, once, an invitation to give it a star. The window asks GitHub for the newest version number; this decides what to do with it.
Nothing is downloaded or installed until the person presses the button."""
import contextlib, hashlib, json, os, re, shutil, subprocess, sys, threading, time, urllib.request, webbrowser
from . import VERSION
from .files import AppError, data_dir, read_json, settings, write_json, write_settings

HOME = "https://github.com/analysis-elhassan/cutwillow"
PAGE = HOME + "/releases/latest"
INSTALLER = PAGE + "/download/Cutwillow-Setup.exe"
ASK = "https://api.github.com/repos/analysis-elhassan/cutwillow/releases/latest"      # the only outside address the window may reach
REST = 3 * 24 * 3600      # how long "Not now" lasts


def number(tag):
    """v0.5.1 -> (0, 5, 1), so that 0.10.0 is newer than 0.9.0. None when it isn't a plain version."""
    m = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", tag if isinstance(tag, str) else "")
    return tuple(map(int, m.groups())) if m else None


def state():
    return {"on": settings().get("updates") is not False, "version": VERSION, "ask": ASK, "star": not settings().get("star"), "self": installed()}


def installed():
    """Only the installed Windows app can replace itself. Run from the code, there is nothing to install."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def turn(on):
    write_settings(updates=bool(on))


def found(tag):
    """What to show for the newest version on GitHub: its number, or None when this copy is up to date."""
    n = number(tag)
    if not n or n <= number(VERSION):
        return {"new": None, "rest": False}
    new, said = ".".join(map(str, n)), settings().get("later")
    age = time.time() - said["at"] if isinstance(said, dict) and said.get("version") == new and isinstance(said.get("at"), (int, float)) else REST
    return {"new": new, "rest": 0 <= age < REST}


def later(new):
    write_settings(later={"version": str(new)[:40], "at": time.time()})


def star(go=False):
    """The invitation is shown once ever, whatever the answer."""
    write_settings(star=True)
    if go:
        webbrowser.open(HOME)


def fetch(notes=False):
    """Opens the download, or the page about it, in the person's own browser. The installer is for the installed Windows app."""
    installer = getattr(sys, "frozen", False) and not notes
    webbrowser.open(INSTALLER if installer else PAGE)
    return {"installer": installer}


# ---------- Update now: download, check, install, open again ----------

MOST = 1 << 30      # nobody's installer is a gigabyte


def _places(new=None):
    """Where the newest version is described, and the installer of one version. Both are fixed addresses: nothing in an answer can
    send the download somewhere else. packaging/check_update.py tries a whole update against a server on the same computer."""
    test = os.environ.get("CUTWILLOW_TEST_UPDATE", "")
    if test.isdigit():
        return f"http://127.0.0.1:{test}/latest", f"http://127.0.0.1:{test}/Cutwillow-Setup.exe"
    return ASK, f"{HOME}/releases/download/v{new}/Cutwillow-Setup.exe"


def _open(address):
    return urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Cutwillow"}), timeout=30)


def newest():
    """(version, size, SHA-256) of the newest installer, as GitHub lists it. GitHub works the SHA-256 out itself when a file is published."""
    with _open(_places()[0]) as r:
        d = json.loads(r.read(5_000_000))
    n = number(d.get("tag_name"))
    if not n or n <= number(VERSION):
        raise AppError("You already have the newest version.")
    for x in d.get("assets") or []:
        m = re.fullmatch(r"sha256:([0-9a-f]{64})", str(x.get("digest")))
        if x.get("name") == "Cutwillow-Setup.exe" and m and isinstance(x.get("size"), int) and 0 < x["size"] < MOST:
            return ".".join(map(str, n)), x["size"], m[1]
    raise AppError("The new version can't be checked, so it wasn't used.")


def _folder():
    return os.path.join(data_dir(), "update")


def _resume():
    return os.path.join(data_dir(), "resume.json")


def clean():
    shutil.rmtree(_folder(), ignore_errors=True)


def _sum(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


class Updater:
    """One update, asked for by the person. stage: None, downloading, ready or failed."""

    def __init__(self):
        self.lock = threading.Lock()
        self.stage, self.version, self.size, self.got, self.error, self.turn = None, None, 0, 0, "", 0
        self.path = self.sha = None

    def look(self):
        return {"stage": self.stage, "version": self.version, "size": self.size, "got": self.got, "error": self.error}

    def start(self):
        with self.lock:
            if self.stage not in ("downloading", "ready"):
                self.turn += 1
                self.stage, self.version, self.size, self.got, self.error = "downloading", None, 0, 0, ""
                threading.Thread(target=self._work, args=(self.turn,), daemon=True).start()
        return self.look()

    def stop(self):
        """The person changed their mind."""
        with self.lock:
            self.turn += 1
            self.stage = None
        return self.look()

    def _work(self, turn):
        try:
            path, sha = self._download(turn)
            stage, error = "ready", ""
        except AppError as e:
            path = sha = None
            stage, error = "failed", str(e)
        except (OSError, ValueError, TypeError, AttributeError):      # offline, or an answer that makes no sense
            path = sha = None
            stage, error = "failed", "The new version couldn't be downloaded. Check your internet connection."
        with self.lock:
            if turn == self.turn:
                self.path, self.sha, self.stage, self.error = path, sha, stage, error

    def _download(self, turn):
        new, size, sha = newest()
        clean()
        os.makedirs(_folder(), exist_ok=True)
        path = os.path.join(_folder(), f"Cutwillow-Setup-{new}-{turn}.exe")
        with self.lock:
            if turn == self.turn:
                self.version, self.size = new, size
        got = 0
        with _open(_places(new)[1]) as r, open(path, "wb") as f:
            while chunk := r.read(1 << 18):
                got += len(chunk)
                if turn != self.turn or got > size:
                    break
                f.write(chunk)
                self.got = got
        if got != size or _sum(path) != sha:
            with contextlib.suppress(OSError):
                os.remove(path)
            raise AppError("The download wasn't complete, or wasn't the file that was published, so it wasn't used.")
        return path, sha

    def install(self, port, token):
        """Starts the installer, which closes what is left of this copy, replaces it and opens the new one. The window stays, and finds
        the new copy at the same address."""
        with self.lock:
            if self.stage != "ready":
                raise AppError("The new version isn't downloaded yet.")
            try:
                if _sum(self.path) != self.sha:      # it may have been waiting for hours
                    raise AppError("The downloaded file changed, so it wasn't used.")
                write_json(_resume(), {"port": port, "token": token, "to": self.version, "at": time.time()})
                _run(self.path)
            except (OSError, AppError) as e:
                with contextlib.suppress(OSError):
                    os.remove(_resume())
                self.stage = "failed"
                self.error = str(e) if isinstance(e, AppError) else "Windows didn't let the installer start."
                raise AppError(self.error)


def _run(setup):
    import ctypes
    free = ctypes.windll.kernel32.SetDllDirectoryW
    env = {k: x for k, x in os.environ.items() if not k.startswith("_PYI_")}      # or the new copy would think it is part of this one
    free(None)      # or the installer could load, and so hold on to, files it has to replace
    try:
        p = subprocess.Popen([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", f"/LOG={os.path.join(data_dir(), 'update.log')}",
                              f"/DIR={os.path.dirname(sys.executable)}", f"/REOPEN={sys.executable}"],
                             cwd=data_dir(), env=env, stdin=subprocess.DEVNULL, creationflags=0x208)      # on its own, not tied to this program
        try:
            code = p.wait(1.5)
        except subprocess.TimeoutExpired:
            return
        raise OSError(f"The installer stopped at once: {code}")
    except OSError:
        free(sys._MEIPASS)
        raise


def commands_running():
    """True while an assistant is using Cutwillow, for example to save a version: the installer would cut it off."""
    if not installed():
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cutwillow-cli.exe", "/FO", "CSV", "/NH"], capture_output=True, timeout=20,
                             stdin=subprocess.DEVNULL, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return False      # an update shouldn't become impossible because Windows wouldn't say
    return b"cutwillow-cli.exe" in out.lower()


def resume():
    """After an update: where the window is waiting, and whether the new version is really here. Once, and only just after."""
    try:
        d = read_json(_resume())
        os.remove(_resume())
        if 0 <= time.time() - d["at"] < 1800 and isinstance(d["token"], str) and len(d["token"]) >= 20:
            return {"port": int(d["port"]), "token": d["token"], "to": d["to"], "done": number(VERSION) >= number(d["to"])}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None
