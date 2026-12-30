"""Teach the assistants that work in a project folder to save versions, with a short marked section in their instruction files."""
import os, re
from .files import AppError, write_atomic
from .project import check_folder

FILES = ("AGENTS.md", "CLAUDE.md")
SECTION = re.compile(r"\n*<!-- cutwillow:start -->.*?<!-- cutwillow:end -->\n?", re.S)
TEXT = """<!-- cutwillow:start -->
## Video versions (Cutwillow)

Cutwillow keeps a version of the video after every change, with the request that led to it.

- Before editing, run `{cmd} guide` once and follow it (in PowerShell, put `&` in front).
- Render to a new file. Never overwrite an earlier video.
- After each render the person asked for, save it as a version with their request word for word, what changed, and the notes it fixes.
- Don't suggest or add music on your own.
- To undo or go back, bring back an earlier version with Cutwillow instead of rebuilding it by hand.
<!-- cutwillow:end -->
"""


def _read(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except UnicodeDecodeError:
        raise AppError(f"{path} isn't a normal text file, so it was left alone.")


def is_set_up(folder):
    return all(os.path.isfile(p) and SECTION.search(_read(p)) for p in (os.path.join(folder, n) for n in FILES))


def set_up(folder, command, remove=False):
    """Add, refresh or remove the section. Everything else in the files stays as it is. -> files that changed"""
    folder, changed = check_folder(folder), []
    texts = {os.path.join(folder, n): _read(os.path.join(folder, n)) for n in FILES}      # read both before writing either
    for path, was in texts.items():
        eol = "\r\n" if "\r\n" in was else "\n"
        rest = SECTION.sub("\n" if not remove else "", was.replace("\r\n", "\n")).rstrip("\n")
        now = rest + "\n" if rest else ""
        if not remove:
            now += ("\n" if now else "") + TEXT.format(cmd=command)
        now = now.replace("\n", eol)
        if now == was or (remove and not SECTION.search(was.replace("\r\n", "\n"))):
            continue
        if now:
            write_atomic(path, now)
        else:
            os.remove(path)      # it held only this section
        changed.append(path)
    return changed
