"""What Cutwillow shows from its GitHub page: a new version and, once, an invitation to give it a star. The window asks GitHub for the newest version number; this decides what to do with it.
Nothing is downloaded or installed until the person presses the button."""
import re, sys, time, webbrowser
from . import VERSION
from .files import settings, write_settings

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
    return {"on": settings().get("updates") is not False, "version": VERSION, "ask": ASK, "star": not settings().get("star")}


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
