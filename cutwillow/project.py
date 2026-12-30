"""The files a video is made from: code, footage, sound. Which ones to keep, and writing them back out."""
import fnmatch, os, re, stat, time
from .files import AppError

IGNORE_FILE = ".cutwillowignore"
MAX_FILES = 20000
SKIP_DIRS = {".git", ".cutwillow", ".cutloom", "node_modules", "venv", ".venv", "__pycache__", ".cache", ".next", "review notes", "$recycle.bin"}
SKIP_FILES = ("thumbs.db", "desktop.ini", ".ds_store", "*.tmp", "*.pyc", "~$*")
SECRET_FILES = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "credentials*.json", "client_secret*.json",
                "service-account*.json", "kaggle.json", "access_token*", ".netrc", ".npmrc", ".pypirc")
SAFE_FILES = (".env.example", ".env.sample", ".env.template", "*.pub")
SECRET_TEXT = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}|\bsk-[A-Za-z0-9_-]{20,}|\bsk_[A-Za-z0-9]{24,}"
    rb"|\bAIza[A-Za-z0-9_-]{35}|\bAKIA[A-Z0-9]{16}\b|\bxox[abprs]-[A-Za-z0-9-]{20,}|\bhf_[A-Za-z0-9]{30,}"
    rb"|(?i:api[_-]?key|secret|password|access[_-]?token)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-+/=.]{20,}[\"']")
TEXT_LIMIT = 2 * 1024 * 1024      # bigger files are footage, not settings


def check_folder(folder):
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        raise AppError(f"Can't find the project folder {folder}")
    home = os.path.expanduser("~")
    whole = [home, os.path.dirname(home)] + [os.path.join(home, d) for d in ("Desktop", "Documents", "Downloads", "Videos", "OneDrive")]
    if os.path.dirname(folder) == folder or os.path.normcase(folder) in {os.path.normcase(p) for p in whole}:
        raise AppError(f"{folder} holds much more than one video project. Choose the folder of this project only.")
    return folder


def _is_link(st):
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == 0xA0000003      # a Windows junction; OneDrive files are fine


def _any(name, patterns):
    return any(fnmatch.fnmatchcase(name.lower(), p) for p in patterns)


def _own_rules(folder):
    try:
        with open(os.path.join(folder, IGNORE_FILE), encoding="utf-8-sig") as f:
            lines = [x.strip().replace("\\", "/").lower() for x in f]
    except FileNotFoundError:
        return []
    return [x for x in lines if x and not x.startswith("#")]


def _ignored(rel, is_dir, rules):
    """'renders/' is a folder anywhere, '*.wav' a name anywhere, 'footage/raw' a path from the project folder."""
    rel, name = rel.lower(), rel.rsplit("/", 1)[-1].lower()
    for r in rules:
        want = r.strip("/")
        if (is_dir or not r.endswith("/")) and fnmatch.fnmatchcase(rel if "/" in r.rstrip("/") else name, want):
            return True
    return False


def scan(folder, skip=()):
    """-> (files, left_out). files: [(relative path, full path, stat)]; left_out: [(relative path, why)] for what a person should know."""
    folder, rules, files, left = check_folder(folder), _own_rules(folder), [], []
    skip = {os.path.normcase(os.path.abspath(p)) for p in skip}

    def fail(e):
        raise AppError(f"Can't read {e.filename}. Close the program that is using it, or add it to {IGNORE_FILE}.")
    for d, dirs, names in os.walk(folder, onerror=fail):
        base = os.path.relpath(d, folder).replace(os.sep, "/")
        base = "" if base == "." else base + "/"
        keep = []
        for n in sorted(dirs):
            full = os.path.join(d, n)
            if n.lower() in SKIP_DIRS or n.startswith(".cutwillow-restore-") or _ignored(base + n, True, rules) or os.path.normcase(full) in skip:
                continue
            if _is_link(os.lstat(full)):
                left.append((base + n, "it is a link to another folder"))
                continue
            keep.append(n)
        dirs[:] = keep
        for n in sorted(names):
            rel, full = base + n, os.path.join(d, n)
            if _any(n, SKIP_FILES) or _ignored(rel, False, rules) or os.path.normcase(full) in skip:
                continue
            st = os.lstat(full)
            if _is_link(st) or not stat.S_ISREG(st.st_mode):
                left.append((rel, "it is a link to another file"))
            elif _any(n, SECRET_FILES) and not _any(n, SAFE_FILES):
                left.append((rel, "it may hold a password or key"))
            else:
                files.append((rel, full, st))
                if len(files) > MAX_FILES:
                    raise AppError(f"This folder has more than {MAX_FILES:,} files. List folders to leave out, one per line, in a file named {IGNORE_FILE}.")
    return files, left


def has_secret(path, size):
    if size > TEXT_LIMIT:
        return False
    with open(path, "rb") as f:
        data = f.read()
    return b"\0" not in data[:8000] and bool(SECRET_TEXT.search(data))


def safe_target(folder, rel):
    """Where a saved file goes. The record could have been edited, so it must stay inside the folder."""
    parts = rel.split("/")
    if any(p in ("", ".", "..") or re.search(r'[\\:*?"<>|\x00-\x1f]', p) or p.lower() in (".git", ".cutwillow", ".cutloom") for p in parts):
        raise AppError(f"This version's record has a file name that isn't allowed: {rel}")
    return os.path.join(folder, *parts)


def free_name(path):
    """path, or 'path 2', 'path 3'... whichever doesn't exist yet."""
    out, i = path, 2
    while os.path.exists(out):
        out, i = f"{path} {i}", i + 1
    return out


def folder_name(text):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f\s]+', " ", text)[:80].strip(" .") or f"Video {int(time.time())}"
