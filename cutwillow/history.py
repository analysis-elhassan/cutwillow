"""Versions of a video, kept next to it in <folder>/.cutwillow:

  objects/ab/<sha256>              every saved file once, named by its contents
  videos/<key>/video.json          title of the video, and where its project files are
  videos/<key>/forks/<id>.json     one file per separate video that was started from this one
  videos/<key>/marks.json          what the person thinks of each version: best, bad and why, changes to undo (its own and earlier ones)
  thumbs/<sha256>.jpg              a small picture of each version, made again when missing
  videos/<key>/rules.json          what must hold in every version, and is checked there (see rules.py)
  videos/<key>/checks/0002.json    whether the video agrees with the list of changes; made again when missing
  videos/<key>/versions/0001.json  one file per version: what was asked, what changed, which object

A version can also keep the project files it was made from. They are listed in a "manifest", which is itself an object.
A version is never changed after it is written. Only restore replaces files of yours, and it keeps today's copies first."""
import contextlib, datetime, hashlib, json, os, re, shutil, threading, time, uuid
from . import notes as notes_mod, project as files_of
from .files import AppError, clock, data_dir, is_video, lock, probe, read_json, same_path, stem, write_atomic, write_json

DIR = ".cutwillow"
OLD_DIR = ".cutloom"      # what early test builds used; still read and added to where it exists
KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
SPARE = 500 * 1024 * 1024      # free space to leave on the disk


def _root(folder):
    old, new = os.path.join(folder, OLD_DIR), os.path.join(folder, DIR)
    return old if os.path.isdir(old) and not os.path.isdir(new) else new


def _versions_dir(folder, key):
    if not KEY.match(key or ""):
        raise AppError("That video history name isn't valid.")
    return os.path.join(_root(folder), "videos", key, "versions")


def object_path(folder, sha):
    if not SHA.match(sha or ""):
        raise AppError("This version's record is damaged.")
    return os.path.join(_root(folder), "objects", sha[:2], sha)


def versions(folder, key):
    """Oldest first."""
    d = _versions_dir(folder, key)
    out = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if re.fullmatch(r"\d{4,}\.json", name):
            try:
                out.append(read_json(os.path.join(d, name)))
            except ValueError:
                raise AppError(f"The record {os.path.join(d, name)} is damaged. The other files are untouched.")
    return out


def version(folder, key, number):
    for v in versions(folder, key):
        if v["number"] == int(number):
            return v
    raise AppError(f"There is no version {number}.")


def videos(folder):
    """Every video with a history in this folder: [{key, title, versions}]"""
    d = os.path.join(_root(folder), "videos")
    out = []
    for key in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if KEY.match(key) and os.path.exists(os.path.join(d, key, "video.json")):
            out.append({"key": key, "title": read_json(os.path.join(d, key, "video.json"))["title"],
                        "versions": versions(folder, key)})
    return out


def _about(folder, key):
    _versions_dir(folder, key)      # checks the key
    return os.path.join(_root(folder), "videos", key, "video.json")


def project_folder(folder, key):
    """Where this video's project files are now, or None. Saved relative to the video, so moving both together is fine."""
    p = read_json(_about(folder, key)).get("project")
    return os.path.normpath(os.path.join(folder, p)) if p else None


def _relative(path, folder):
    try:
        return os.path.relpath(path, folder)
    except ValueError:      # on another drive
        return path


def _remember_project(folder, key, project):
    rel = _relative(project, folder)
    about = read_json(_about(folder, key))
    if about.get("project") != rel:
        write_json(_about(folder, key), {**about, "project": rel})


def project_files(folder, v):
    """The files kept with a version: [{path, size, mtime, sha256}], empty when only the video was kept."""
    if not v.get("project"):
        return []
    try:
        with open(object_path(folder, v["project"]["manifest"]), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise AppError(f"The list of project files for version {v['number']} is missing.")
    if hashlib.sha256(data).hexdigest() != v["project"]["manifest"]:
        raise AppError(f"The list of project files for version {v['number']} is damaged.")
    return json.loads(data)["files"]


_TIME = r"(\d+(?::[0-5]?\d){1,2}(?:\.\d+)?|\d+(?:\.\d+)?s)"
_WHEN = re.compile(rf"^\s*{_TIME}(?:\s*(?:-|–|to)\s*{_TIME})?[\s:,]*", re.I)
_FIXES = re.compile(r"\s*\(fixes ([0-9a-z-]+)\)\s*$", re.I)
_SHIFT = re.compile(r"^(cut|removed|added|add|inserted)\s+(\d+(?:\.\d+)?)\s*s(?:ec(?:onds?)?)?\b", re.I)


def _seconds(text):
    out = 0.0
    for part in text.rstrip("sS").split(":"):
        out = out * 60 + float(part)
    return round(out, 3)


def parse_change(text):
    """'0:04-0:09 new b-roll (fixes ab12cd34)' -> {text, label, start, end, note, shift}; only what the text says.
    Times are in the new video. shift: seconds the video got longer (or, below zero, shorter) at that point."""
    out = {}
    if m := _FIXES.search(text):
        out["note"], text = m[1], text[:m.start()]
    text = out["text"] = text.strip()
    if m := _WHEN.match(text):
        out["start"] = _seconds(m[1])
        out["end"] = _seconds(m[2]) if m[2] else out["start"]
        if out["end"] < out["start"]:
            raise AppError(f"This change ends before it starts: {text}")
        text = text[m.end():]
    out["label"] = text.strip() or out["text"]
    if m := _SHIFT.match(out["label"]):
        out["shift"] = float(m[2]) * (-1 if m[1].lower() in ("cut", "removed") else 1)
    return out


def edits(v):
    """The changes of a version with their places in the video. Older records only have the text."""
    if "edits" in v:
        return v["edits"]
    out = []
    for text in v["changes"]:
        try:
            out.append(parse_change(text))
        except AppError:
            out.append({"text": text, "label": text})
    return out


def forks(folder, key):
    """Separate videos started from this one: [{id, number, title, key, folder, saved}], oldest first."""
    d, out = os.path.join(os.path.dirname(_versions_dir(folder, key)), "forks"), []
    for name in os.listdir(d) if os.path.isdir(d) else []:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):      # one bad link must not hide the video
            f = read_json(os.path.join(d, name))
            home = os.path.normpath(os.path.join(folder, f["path"]))
            missing = not os.path.isfile(_about(home, f["key"]))
            out.append({**f, "folder": home, "missing": missing, "video": None if missing else newest_file(home, f["key"])})
    return sorted(out, key=lambda f: f["saved"])


def chain(past, number):
    """A version and everything it was built on, newest first. After going back to V1, V2 is no longer part of it.
    base: a quick edit that was made on an older version than the newest."""
    by, out = {v["number"]: v for v in past}, []
    while number in by and number not in out:
        out.append(number)
        number = by[number]["from"] if by[number]["kind"] == "restore" else by[number].get("base") or number - 1
    return out


def _made(n):
    if n.get("at"):
        return n["at"]
    try:
        return datetime.datetime.strptime(n["created"], "%Y-%m-%dT%H:%M:%S%z").timestamp() + 1
    except (KeyError, TypeError, ValueError):
        return 0


def placed_notes(folder, past):
    """Every note on this video, each with the version it was written on. One file can have been several versions."""
    out = []
    for name in dict.fromkeys(v["file"] for v in past):
        mine = [v for v in past if v["file"] == name]
        for n in notes_mod.load(os.path.join(folder, name))[0]:
            on = [v["number"] for v in mine if v["saved"] <= _made(n) and v["number"] < n.get("fixedIn", 1e9)]
            out.append({**n, "file": name, "version": on[-1] if on else mine[0]["number"]})
    return out


def open_notes(folder, past, number):
    """The notes a new version should deal with: everything still open on this version and the ones before it."""
    line = chain(past, number)
    return [n for n in placed_notes(folder, past) if n["version"] in line and not n.get("done")]


def carried(path):
    """Notes from earlier versions that are still open."""
    folder, h = os.path.dirname(path), lookup(path)
    if not h:
        return []
    now = h["current"] or [v["number"] for v in h["versions"] if v["file"].lower() == os.path.basename(path).lower()][-1]
    return [n for n in open_notes(folder, h["versions"], now) if n["file"].lower() != os.path.basename(path).lower()]


def newest_file(folder, key):
    """The newest version that is still a file in the folder, to open that video."""
    for v in reversed(versions(folder, key)):
        p = os.path.join(folder, v["file"])
        if os.path.isfile(p):
            return p


def origin(past):
    """For a video that was started from another one: what it came from, and whether that is still there."""
    src = past[0].get("from") if past and past[0]["kind"] == "fork" else None
    if not src:
        return None
    try:
        video = newest_file(src["folder"], src["key"])
    except (AppError, OSError):
        video = None
    return {"title": src["title"], "number": src["number"], "video": video}


def _marks_path(folder, key):
    return os.path.join(os.path.dirname(_versions_dir(folder, key)), "marks.json")


def marks(folder, key):
    """What the person thinks of each version: {number: {mark: best|bad|None, why, undo: [places in the list of changes],
    earlier: [[version, place] of a change from before it, to undo from here]}}"""
    try:
        return {int(n): {"mark": m.get("mark"), "why": m.get("why") or "", "undo": m.get("undo") or [],
                         "earlier": m.get("earlier") or []} for n, m in read_json(_marks_path(folder, key)).items()}
    except (OSError, ValueError, AttributeError):      # never worth hiding the versions for
        return {}


def mark(folder, key, number, mark=None, why="", undo=(), earlier=()):
    """Remember what the person thinks of a version. The version itself never changes."""
    v, why = version(folder, key, number), re.sub(r"\s+", " ", str(why or "")).strip()[:300]
    if mark not in (None, "best", "bad"):
        raise AppError("A version can be marked best, bad or neither.")
    if files_of.SECRET_TEXT.search(why.encode("utf-8", "replace")):
        raise AppError("The text seems to contain a password or key. Take it out, then save again.")
    undo = sorted({i for i in undo if type(i) is int and 0 <= i < len(edits(v))})
    past = versions(folder, key)
    before = {x["number"]: len(edits(x)) for x in past if x["number"] in chain(past, v["number"])[1:] and not x.get("tool")}
    earlier = sorted({(n, i) for n, i in (x for x in earlier if isinstance(x, (list, tuple)) and len(x) == 2)
                      if type(n) is int and type(i) is int and 0 <= i < before.get(n, 0)})
    with lock(os.path.join(_root(folder), "lock"), wait=30):
        now = marks(folder, key)
        if mark == "best":      # there is one best
            for m in now.values():
                m["mark"] = None if m["mark"] == "best" else m["mark"]
        now[v["number"]] = {"mark": mark, "why": why if mark == "bad" else "", "undo": undo, "earlier": [list(x) for x in earlier]}
        write_json(_marks_path(folder, key), {str(n): m for n, m in sorted(now.items()) if m["mark"] or m["undo"] or m["earlier"]})


def wishes(path):
    """What the next version should also respect: single changes to undo, and what failed before. -> (undo, failed)"""
    folder, h = os.path.dirname(path), lookup(path)
    if not h:
        return [], []
    said, now = marks(folder, h["key"]), h["current"]
    mine, by = said.get(now, {}), {v["number"]: edits(v) for v in h["versions"]}
    undo = [e["text"] for i, e in enumerate(by.get(now, [])) if i in mine.get("undo", [])]
    undo += [f"{by[n][i]['text']} (from V{n}, with the time it had there)" for n, i in mine.get("earlier", [])]
    return undo, [(n, m["why"]) for n, m in said.items() if m["mark"] == "bad" and m["why"] and n != now]


def keep_first(path, into=None):
    """Before Cutwillow edits a video itself: the video as it is now becomes a version, when it isn't one yet. -> its history
    into: the video it is the next version of; without it, one that was never saved starts a history of its own."""
    h = lookup(path)
    if h and h["current"]:
        return h
    key = h["key"] if h else into
    home = key and project_folder(os.path.dirname(path), key)
    save(path, video=key, new=not key, prompts=["The video as it was before a quick edit"] if key else (), summary="Before the quick edit" if key else "Original", made_by="You", project=None if home and os.path.isdir(home) else False)
    return lookup(path)


def made_from(folder, h, extra):
    """For save(), after a quick edit of the version that h is about. Made from an older one than the newest, it says so and keeps
    the project files that the older one had; the project folder itself belongs to the newest and stays as it is."""
    if h["current"] == h["versions"][-1]["number"]:
        home = project_folder(folder, h["key"])
        return {"project": None if home and os.path.isdir(home) else False, "extra": extra}
    had = next(v for v in h["versions"] if v["number"] == h["current"]).get("project")
    return {"project": False, "extra": {**extra, "base": h["current"], **({"project": {**had, "diff": {}}} if had else {})}}


def taken_out(path):
    """What Cutwillow did itself since an assistant last made a version: silences it cut, and captions. -> [(number, the one it was made from, version)]
    The project an assistant works from doesn't know about it, so a new render would lose it."""
    h, out = lookup(path), []
    if not h or not h["current"]:
        return out
    line, by = chain(h["versions"], h["current"]), {v["number"]: v for v in h["versions"]}
    until = None
    for n, older in zip(line, line[1:]):
        if until and n != until:      # captions that were corrected in a later version
            continue
        until = None
        if by[n]["kind"] == "restore":      # the same as the version it came from, which is next
            continue
        if by[n].get("tool") == "captions":
            until = by[n]["captions"]["under"]
            out.insert(0, (n, until, by[n]))
        elif by[n].get("tool"):
            out.insert(0, (n, older, by[n]))
        else:
            break
    return out


def captioned(path):
    """The captions that Cutwillow put on this picture, if they are still in it. -> {number, under: the version without them, exact: nothing was done after}"""
    h, exact = lookup(path), True
    if h and h["current"]:
        by = {v["number"]: v for v in h["versions"]}
        for v in (by[n] for n in chain(h["versions"], h["current"])):
            if v["kind"] == "restore":
                continue
            if v.get("tool") == "captions":
                return {"number": v["number"], "under": v["captions"]["under"], "exact": exact}
            if not v.get("tool"):
                break
            exact = False
    return None


def thumb_path(folder, sha):
    object_path(folder, sha)      # checks the name
    return os.path.join(_root(folder), "thumbs", f"{sha}.jpg")


_reading = threading.Lock()


def _unchanged(v, path, sure=True):
    """Is this file still that version? The same size and date is enough. A copied folder has new dates, so then the
    contents decide: a few places first, and the whole file only when those agree.
    sure=False stops after the few places, for lists of many files."""
    st = os.stat(path)
    if v["size"] != st.st_size:
        return False
    if v["mtime"] == st.st_mtime_ns:
        return True
    known = _known().get(os.path.abspath(path))
    if known and known[:2] == [st.st_size, st.st_mtime_ns]:
        return known[2] == v["sha256"]
    if not _looks_same(path, object_path(os.path.dirname(path), v["sha256"]), st.st_size):
        return False
    return not sure or _contents(path) == v["sha256"]


def _looks_same(a, b, size, places=8, piece=1 << 16):
    """Compare a few places, from the first bytes to the last."""
    try:
        with open(a, "rb") as x, open(b, "rb") as y:
            for i in range(places):
                at = max(0, size - piece) * i // (places - 1)
                x.seek(at)
                y.seek(at)
                if x.read(piece) != y.read(piece):
                    return False
        return True
    except FileNotFoundError:      # no saved copy to compare with, so only the whole file can tell
        return True


def _known():
    """Files that were read in full before: {path: [size, mtime, sha256]}"""
    try:
        return dict(read_json(os.path.join(data_dir(), "contents.json")))
    except (OSError, ValueError, TypeError):
        return {}


def _contents(path):
    """The sha256 of a file, remembered until its size or date changes. None if something is writing to it."""
    path = os.path.abspath(path)
    with _reading:      # the window asks again every few seconds; a big file is still read only once
        st, known = os.stat(path), _known()
        facts = [st.st_size, st.st_mtime_ns]
        if path in known and known[path][:2] == facts:
            return known[path][2]
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1 << 22):
                h.update(chunk)
        st = os.stat(path)
        if facts != [st.st_size, st.st_mtime_ns]:
            return None
        known.pop(path, None)
        known[path] = [*facts, h.hexdigest()]
        with contextlib.suppress(OSError):
            write_json(os.path.join(data_dir(), "contents.json"), dict(list(known.items())[-500:]))
        return h.hexdigest()


def lookup(path):
    """Which history does this file belong to? -> {key, title, versions, current} or None.
    current is the version this file is right now, or None if it changed since it was saved."""
    folder, name = os.path.dirname(path), os.path.basename(path)
    best = None
    for h in videos(folder):
        mine = [v for v in h["versions"] if v["file"].lower() == name.lower()]
        if mine and (best is None or mine[-1]["saved"] > best[0]):
            now = next((v["number"] for v in reversed(mine) if _unchanged(v, path)), None)
            best = (mine[-1]["saved"], {**h, "current": now, "project": project_folder(folder, h["key"]), "forks": forks(folder, h["key"])})
    return best and best[1]


def same_as(path, all_videos):
    """For a video without a history: the newest saved version in this folder that holds exactly the same video, or None.
    Only a file of the same size that agrees in a few places is read in full, and only once."""
    folder, size = os.path.dirname(path), os.path.getsize(path)
    for h in all_videos:
        for v in reversed(h["versions"]):
            if v["size"] == size and _looks_same(path, object_path(folder, v["sha256"]), size) and _contents(path) == v["sha256"]:
                return {"key": h["key"], "title": h["title"], "number": v["number"], "name": v["file"], "video": newest_file(folder, h["key"])}
    return None


def _room(folder, size, what):
    free = shutil.disk_usage(folder).free
    if free < size + SPARE:
        raise AppError(f"Not enough disk space: {what} needs {size / 1e9:.1f} GB and only {free / 1e9:.1f} GB is free.")


def _copy(src, dst):
    """Copy a file and return the sha256 of what was copied."""
    h = hashlib.sha256()
    with open(src, "rb") as a, open(dst, "wb") as b:
        while chunk := a.read(1 << 22):
            h.update(chunk)
            b.write(chunk)
        b.flush()
        os.fsync(b.fileno())
    return h.hexdigest()


def _store(folder, path):
    """Copy the file into the store. -> (its sha256, its facts at that moment)"""
    before = os.stat(path)
    os.makedirs(os.path.join(_root(folder), "objects"), exist_ok=True)
    tmp = os.path.join(_root(folder), "objects", f".tmp-{os.getpid()}-{time.time_ns()}")
    try:
        sha = _copy(path, tmp)
        after = os.stat(path)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise AppError(f"{os.path.basename(path)} changed while it was being saved. Wait until nothing is writing to it, then save again.")
        obj = object_path(folder, sha)
        if not os.path.exists(obj):
            os.makedirs(os.path.dirname(obj), exist_ok=True)
            os.replace(tmp, obj)
        return sha, before
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _store_project(folder, project, before):
    """Keep every project file. before: the previous version's files, so unchanged ones aren't read again."""
    found, left = files_of.scan(project, skip=[_root(folder)])
    old, out, new = {f["path"]: f for f in before}, [], []
    for rel, full, st in found:
        was = old.get(rel)
        if was and (was["size"], was["mtime"]) == (st.st_size, st.st_mtime_ns) and os.path.exists(object_path(folder, was["sha256"])):
            out.append(was)
        elif files_of.has_secret(full, st.st_size):
            left.append((rel, "it seems to contain a password or key"))
        else:
            new.append((rel, full, st))
    _room(folder, sum(st.st_size for _, _, st in new), "keeping the project files")
    for rel, full, _ in new:
        sha, st = _store(folder, full)
        out.append({"path": rel, "size": st.st_size, "mtime": st.st_mtime_ns, "sha256": sha})
    out.sort(key=lambda f: f["path"])
    data = json.dumps({"format": 1, "files": out}, ensure_ascii=False).encode("utf-8")
    sha = hashlib.sha256(data).hexdigest()
    if not os.path.exists(object_path(folder, sha)):
        write_atomic(object_path(folder, sha), data)
    now = {f["path"]: f["sha256"] for f in out}
    diff = {"added": [p for p in now if p not in old], "changed": [p for p in now if p in old and old[p]["sha256"] != now[p]],
            "removed": [p for p in old if p not in now]} if before else {}
    return {"manifest": sha, "files": len(out), "bytes": sum(f["size"] for f in out),
            "leftOut": [{"path": p, "why": w} for p, w in left[:200]],
            "diff": {k: {"count": len(v), "paths": v[:20]} for k, v in diff.items() if v}}


def _write_out(folder, v, dest):
    """Write a version's project files and its video into a new folder. It appears complete or not at all."""
    files = project_files(folder, v)
    targets = [(files_of.safe_target(dest, f["path"]), f) for f in files]
    video = None
    if v.get("sha256"):      # by name and contents: another file could hold the same bytes
        video = next((t for t, f in targets if f["sha256"] == v["sha256"] and os.path.basename(t) == v["file"]), None)
        if not video:
            video = files_of.safe_target(dest, v["file"])
            targets = [(t, f) for t, f in targets if not same_path(t, video)] + [(video, v)]
    parent, tmp = os.path.dirname(dest), f"{dest}.part-{time.time_ns()}"
    _room(parent, sum(f["size"] for _, f in targets), "this copy")
    try:
        for target, f in targets:
            t = os.path.join(tmp, os.path.relpath(target, dest))
            os.makedirs(os.path.dirname(t), exist_ok=True)
            obj = object_path(folder, f["sha256"])
            if not os.path.exists(obj):
                raise AppError(f"The saved copy of {os.path.basename(target)} is missing, so nothing was written.")
            if _copy(obj, t) != f["sha256"]:
                raise AppError(f"The saved copy of {os.path.basename(target)} is damaged, so nothing was written.")
            os.utime(t, ns=(f["mtime"], f["mtime"]))
        for attempt in range(8):      # antivirus or OneDrive can hold a new folder for a moment
            try:
                os.rename(tmp, dest)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.2 * (attempt + 1))
    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
    return video or dest


def _put_back(folder, old, home, now):
    """Make the project folder's files match an old version. now: today's files, already kept in the store.
    Newer files stay where they are. If anything goes wrong, every file goes back as it was."""
    have = {f["path"]: f["sha256"] for f in now}
    todo = [(files_of.safe_target(home, f["path"]), f) for f in project_files(folder, old)
            if have.get(f["path"]) != f["sha256"]]
    todo = [(t, f) for t, f in todo if not same_path(t, os.path.join(folder, old["file"]))]      # the video comes back as a new file
    _room(home, sum(f["size"] for _, f in todo), "bringing the project files back")
    work, done = os.path.join(home, f".cutwillow-restore-{time.time_ns()}"), []
    try:
        for i, (target, f) in enumerate(todo):      # everything is copied and checked before the first file is replaced
            if os.path.exists(target) and f["path"] not in have:
                raise AppError(f"{target} is in the way, and Cutwillow keeps no copy of it. Move it, then try again.")
            os.makedirs(work, exist_ok=True)
            obj = object_path(folder, f["sha256"])
            if not os.path.exists(obj) or _copy(obj, os.path.join(work, f"{i}.new")) != f["sha256"]:
                raise AppError(f"The saved copy of {f['path']} is missing or damaged, so nothing was changed.")
            os.utime(os.path.join(work, f"{i}.new"), ns=(f["mtime"], f["mtime"]))
        try:
            for i, (target, f) in enumerate(todo):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                was = os.path.join(work, f"{i}.old")
                if os.path.exists(target):
                    os.replace(target, was)
                done.append((target, was))
                os.replace(os.path.join(work, f"{i}.new"), target)
        except BaseException as e:
            for target, was in reversed(done):
                if os.path.exists(was):
                    os.replace(was, target)
                elif os.path.exists(target):
                    os.remove(target)
            if isinstance(e, PermissionError):
                raise AppError(f"{e.filename} is open in another program, so nothing was changed. Close it, then try again.")
            raise
    finally:
        if os.path.isdir(work):
            shutil.rmtree(work, ignore_errors=True)
    return [f["path"] for _, f in todo]


def _beside(base, name):
    """A new folder next to base, or inside it when base is a place like the Desktop."""
    try:
        files_of.check_folder(base)
        base = os.path.dirname(base)
    except AppError:
        pass
    return files_of.free_name(os.path.join(base, files_of.folder_name(name)))


def _new_key(folder, title):
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48].strip("-") or "video"
    key, n = base, 2
    while os.path.exists(os.path.join(_root(folder), "videos", key)):
        key, n = f"{base}-{n}", n + 1
    return key


def _write(folder, key, record):
    d = _versions_dir(folder, key)
    path = os.path.join(d, f"{record['number']:04d}.json")
    if os.path.exists(path):
        raise AppError(f"Version {record['number']} already exists.")
    write_json(path, record)


def save(path, prompts=(), summary="", changes=(), resolves=(), video=None, new=False, title=None, made_by=None, project=None, made=None, extra=None):
    """Keep this file as the next version. -> (key, version record)
    project: the folder the video is made from. It is remembered; False keeps only the video this time."""
    path = os.path.abspath(path)
    if not is_video(path):
        raise AppError(f"Can't find a video at {path}")
    prompts = [p.strip() for p in prompts if p and p.strip()]
    placed = [parse_change(c) for c in changes if c and c.strip()]
    changes = [c["text"] for c in placed]
    resolves = [*resolves, *(c["note"] for c in placed if "note" in c)]
    if any(files_of.SECRET_TEXT.search(t.encode("utf-8", "replace")) for t in [*prompts, *changes, summary, made or ""]):
        raise AppError("The text seems to contain a password or key. Take it out, then save again.")
    folder = os.path.dirname(path)
    if project:
        project = files_of.check_folder(project)
    with lock(os.path.join(_root(folder), "lock"), wait=600):
        known = videos(folder)
        if video:
            match = [h for h in known if video.lower() in (h["key"], h["title"].lower())]
            if not match:
                raise AppError(f"No video called '{video}' has a history here. There is: {', '.join(h['key'] for h in known) or 'none yet'}.")
            hist = match[0]
        elif new:
            hist = None
        else:
            hist = lookup(path)
            if not hist and known:
                raise AppError("Is this a new version of a video already here, or a separate video? Say --video "
                                   + " or --video ".join(h["key"] for h in known) + ", or --new.")
        past = hist["versions"] if hist else []
        if past and not prompts:
            raise AppError("Say what was asked for this version (--prompt), so the history stays useful.")

        # Find the notes this version fixes before anything is written.
        wanted, found = set(resolves), {}
        for name in dict.fromkeys(v["file"] for v in reversed(past)):
            src = os.path.join(folder, name)
            for n in notes_mod.load(src)[0]:
                if n["id"] in wanted and n["id"] not in {x["id"] for _, x in found.values()}:
                    found[n["id"]] = (src, n)
        if missing := wanted - set(found):
            raise AppError(f"No note with id {', '.join(sorted(missing))} on this video. Run the notes command to list them.")

        if project is None and hist:
            project = project_folder(folder, hist["key"])
            if project and not os.path.isdir(project):
                raise AppError(f"The project folder {project} isn't there any more. Say where it is with --project, or use --video-only.")
        info = probe(path)
        late = next((c for c in placed if c.get("start", 0) > info.get("duration", 1e9) + 0.5), None)
        if late:
            raise AppError(f"This change starts at {clock(late['start'])}, but the video is {clock(info['duration'])} long. Use times in the new video: {late['text']}")
        _room(folder, os.path.getsize(path), "this version")
        sha, st = _store(folder, path)
        last = past[-1] if past else None
        kept = None
        if project:
            before = next((v for v in reversed(past) if v.get("project")), None)
            kept = _store_project(folder, project, project_files(folder, before) if before else [])
        if last and last["sha256"] == sha and (not kept or (last.get("project") and not kept["diff"])):
            raise AppError(f"Nothing changed: this file is the same as version {last['number']}.")
        if hist:
            key = hist["key"]
        else:
            title = (title or stem(path)).strip()
            key = _new_key(folder, title)
            write_json(os.path.join(_root(folder), "videos", key, "video.json"),
                       {"format": 1, "title": title, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        record = {"format": 1, "number": past[-1]["number"] + 1 if past else 1, "kind": "save",
                  "saved": time.time(), "summary": summary.strip() or (prompts[0][:120] if prompts else "First version"),
                  "prompts": prompts, "changes": changes, "edits": placed, "madeBy": made_by, **({"made": made.strip()[:300]} if made and made.strip() else {}),
                  "resolved": [{"id": n["id"], "seconds": n.get("seconds"), "text": n["text"]} for _, n in found.values()],
                  "file": os.path.basename(path), "size": st.st_size, "mtime": st.st_mtime_ns, "sha256": sha, **info, **({"project": kept} if kept else {}), **(extra or {})}
        _write(folder, key, record)
        if project:
            _remember_project(folder, key, project)
        for src in {s for s, _ in found.values()}:
            notes_mod.resolve(src, {i for i, (s, _) in found.items() if s == src}, record["number"])
        return key, record


def restore(folder, key, number):
    """Bring a version back, recorded as the next version. The video comes back as a new file.
    Project files go back to how they were; today's copies are kept in the record first (see rescue)."""
    with lock(os.path.join(_root(folder), "lock"), wait=600):
        old = version(folder, key, number)
        past = versions(folder, key)
        obj = object_path(folder, old["sha256"])
        if not os.path.exists(obj):
            raise AppError(f"The saved copy of version {number} is missing from {_root(folder)}.")
        _room(folder, old["size"], "bringing this version back")
        n = past[-1]["number"] + 1
        base, ext = os.path.splitext(old["file"])
        base = re.sub(r" \(V\d+, from V\d+\)( \d+)?$", "", base)
        name, i = f"{base} (V{n}, from V{number}){ext}", 2
        while os.path.exists(os.path.join(folder, name)):
            name, i = f"{base} (V{n}, from V{number}) {i}{ext}", i + 1
        dest, tmp = os.path.join(folder, name), os.path.join(_root(folder), f".restore-{time.time_ns()}")
        home, extra = None, {}
        try:
            if _copy(obj, tmp) != old["sha256"]:
                raise AppError(f"The saved copy of version {number} is damaged, so it was not brought back.")
            if old.get("project"):
                home = project_folder(folder, key)
                if home and os.path.isdir(home):
                    latest = next(v for v in reversed(past) if v.get("project"))
                    today = _store_project(folder, home, project_files(folder, latest))
                    now = project_files(folder, {"number": n, "project": today})
                    extra = {"project": {**old["project"], "diff": {}}, "putBack": _put_back(folder, old, home, now)}
                    saved = {f["sha256"] for v in past for f in project_files(folder, v)}
                    if any(f["path"] in extra["putBack"] and f["sha256"] not in saved for f in now):
                        extra["replaced"] = today      # work that was in no version yet
                else:
                    home = _beside(folder, f"{os.path.basename(folder)} project")
                    _write_out(folder, old, home)
                    _remember_project(folder, key, home)
                    extra = {"project": {**old["project"], "diff": {}}}
            os.rename(tmp, dest)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        st = os.stat(dest)
        record = {**old, "number": n, "kind": "restore", "from": int(number), "saved": time.time(),
                  "summary": f"Back to V{number}: {old['summary']}"[:200], "prompts": [], "changes": [], "edits": [], "resolved": [],
                  "madeBy": None, "file": name, "size": st.st_size, "mtime": st.st_mtime_ns, **extra}
        record.pop("lineage", None)
        _write(folder, key, record)
        return dest, {**record, "projectFolder": home}


def rescue(folder, key, number):
    """Unsaved project files that a restore replaced, written into a new folder."""
    with lock(os.path.join(_root(folder), "lock"), wait=600):
        v = version(folder, key, number)
        if not v.get("replaced"):
            raise AppError(f"Version {number} didn't replace any unsaved files.")
        dest = _beside(project_folder(folder, key) or folder, f"Unsaved files from before V{number}")
        return _write_out(folder, {"number": number, "project": v["replaced"]}, dest)


def lineage(folder, key, number):
    """How a version came to be: every request and change up to it, including those from before a fork."""
    out = []
    for v in versions(folder, key):
        if v["number"] <= int(number):
            out += v.get("lineage") or []
            if v["prompts"] or v["changes"]:
                out.append({k: v[k] for k in ("prompts", "changes", "summary")})
    return out


def fork(folder, key, number, to=None, title=None, made_by=None):
    """Start a separate video from a version, in a new folder with its own history. -> (video path, key, record)"""
    with lock(os.path.join(_root(folder), "lock"), wait=600):
        old = version(folder, key, number)
        source = next(h["title"] for h in videos(folder) if h["key"] == key)
        title = (title or f"{source} remix").strip()
        home = project_folder(folder, key) or folder
        if to:
            dest = os.path.abspath(to)
            if os.path.exists(dest):
                raise AppError(f"{dest} already exists. Choose a new folder, so nothing gets mixed up.")
            if not os.path.isdir(os.path.dirname(dest)):
                raise AppError(f"Can't find the folder {os.path.dirname(dest)}")
            if old.get("project") and os.path.normcase(dest).startswith(os.path.normcase(home).rstrip("\\/") + os.sep):
                raise AppError("Choose a place outside the original project folder, so the two stay separate.")
        else:
            dest = _beside(home, title)
        path = _write_out(folder, old, dest)
        story = lineage(folder, key, number)
    link = uuid.uuid4().hex[:12]      # the same on both sides, so they can be matched after a folder is moved
    try:
        new_key, record = save(path, summary=f"Started from {source} V{number}", new=True, title=title, made_by=made_by,
                               project=dest if old.get("project") else None,
                               extra={"kind": "fork", "from": {"id": link, "title": source, "key": key, "number": int(number), "folder": folder}, "lineage": story})
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)      # made a moment ago by this command
        raise
    with contextlib.suppress(OSError):      # the new video knows where it came from even if this can't be written
        write_json(os.path.join(os.path.dirname(_versions_dir(folder, key)), "forks", f"{link}.json"),
                   {"id": link, "number": int(number), "title": title, "key": new_key, "path": _relative(os.path.dirname(path), folder), "saved": record["saved"]})
    from . import rules
    with contextlib.suppress(OSError, AppError):      # the new video is complete without them
        rules.carry(folder, key, os.path.dirname(path), new_key)
    return path, new_key, record


def verify(folder):
    """Re-read every saved copy. -> list of problems, empty when all is well."""
    bad, seen = [], {}

    def state(sha):
        if sha not in seen:
            try:
                h = hashlib.sha256()
                with open(object_path(folder, sha), "rb") as f:
                    while chunk := f.read(1 << 22):
                        h.update(chunk)
                seen[sha] = None if h.hexdigest() == sha else "is damaged"
            except FileNotFoundError:
                seen[sha] = "is missing"
        return seen[sha]
    for h in videos(folder):
        for v in h["versions"]:
            name = f"{h['title']} V{v['number']}"
            if state(v["sha256"]):
                bad.append(f"{name}: the saved copy {state(v['sha256'])}")
            try:
                kept = project_files(folder, v) + (project_files(folder, {**v, "project": v["replaced"]}) if v.get("replaced") else [])
                bad += [f"{name}: the saved copy of {f['path']} {state(f['sha256'])}" for f in kept if state(f["sha256"])]
            except AppError as e:
                bad.append(f"{name}: {e}")
    return bad


def stored_bytes(folder):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(os.path.join(_root(folder), "objects")) for f in fs)
