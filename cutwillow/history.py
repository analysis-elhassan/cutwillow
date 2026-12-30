"""Versions of a video, kept next to it in <folder>/.cutwillow:

  objects/ab/<sha256>              every saved video once, named by its contents
  videos/<key>/video.json          title of the video
  videos/<key>/versions/0001.json  one file per version: what was asked, what changed, which object

A version is never changed after it is written, and no command deletes or overwrites a video file."""
import hashlib, os, re, shutil, time
from . import notes as notes_mod
from .files import AppError, is_video, lock, probe, read_json, same_path, stem, write_json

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


def _unchanged(v, path):
    st = os.stat(path)
    return v["size"] == st.st_size and v["mtime"] == st.st_mtime_ns


def lookup(path):
    """Which history does this file belong to? -> {key, title, versions, current} or None.
    current is the version this file is right now, or None if it changed since it was saved."""
    folder, name = os.path.dirname(path), os.path.basename(path)
    best = None
    for h in videos(folder):
        mine = [v for v in h["versions"] if v["file"].lower() == name.lower()]
        if mine and (best is None or mine[-1]["saved"] > best[0]):
            now = next((v["number"] for v in reversed(mine) if _unchanged(v, path)), None)
            best = (mine[-1]["saved"], {**h, "current": now})
    return best and best[1]


def _store(folder, path):
    """Copy the file into the store and return its sha256. The bytes are hashed as they are copied."""
    before = os.stat(path)
    free = shutil.disk_usage(folder).free
    if free < before.st_size + SPARE:
        raise AppError(f"Not enough disk space: this version needs {before.st_size / 1e9:.1f} GB and only {free / 1e9:.1f} GB is free.")
    os.makedirs(os.path.join(_root(folder), "objects"), exist_ok=True)
    tmp = os.path.join(_root(folder), "objects", f".tmp-{os.getpid()}-{time.time_ns()}")
    h = hashlib.sha256()
    try:
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            while chunk := src.read(1 << 22):
                h.update(chunk)
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
        after = os.stat(path)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise AppError("The video changed while it was being saved. Wait for the render to finish, then save again.")
        sha = h.hexdigest()
        obj = object_path(folder, sha)
        if not os.path.exists(obj):
            os.makedirs(os.path.dirname(obj), exist_ok=True)
            os.replace(tmp, obj)
        return sha, before
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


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


def save(path, prompts=(), summary="", changes=(), resolves=(), video=None, new=False, title=None, made_by=None):
    """Keep this file as the next version. -> (key, version record)"""
    path = os.path.abspath(path)
    if not is_video(path):
        raise AppError(f"Can't find a video at {path}")
    prompts = [p.strip() for p in prompts if p and p.strip()]
    changes = [c.strip() for c in changes if c and c.strip()]
    folder = os.path.dirname(path)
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

        sha, st = _store(folder, path)
        if past and past[-1]["sha256"] == sha:
            raise AppError(f"Nothing changed: this file is the same as version {past[-1]['number']}.")
        if hist:
            key = hist["key"]
        else:
            title = (title or stem(path)).strip()
            key = _new_key(folder, title)
            write_json(os.path.join(_root(folder), "videos", key, "video.json"),
                       {"format": 1, "title": title, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
        info = probe(path)
        record = {"format": 1, "number": past[-1]["number"] + 1 if past else 1, "kind": "save",
                  "saved": time.time(), "summary": summary.strip() or (prompts[0][:120] if prompts else "First version"),
                  "prompts": prompts, "changes": changes, "madeBy": made_by,
                  "resolved": [{"id": n["id"], "seconds": n.get("seconds"), "text": n["text"]} for _, n in found.values()],
                  "file": os.path.basename(path), "size": st.st_size, "mtime": st.st_mtime_ns, "sha256": sha, **info}
        _write(folder, key, record)
        for src in {s for s, _ in found.values()}:
            notes_mod.resolve(src, {i for i, (s, _) in found.items() if s == src}, record["number"])
        return key, record


def restore(folder, key, number):
    """Bring a version back as a new file, recorded as the next version. Existing files are left alone."""
    with lock(os.path.join(_root(folder), "lock"), wait=600):
        old = version(folder, key, number)
        past = versions(folder, key)
        obj = object_path(folder, old["sha256"])
        if not os.path.exists(obj):
            raise AppError(f"The saved copy of version {number} is missing from {_root(folder)}.")
        if shutil.disk_usage(folder).free < old["size"] + SPARE:
            raise AppError("Not enough disk space to bring this version back.")
        n = past[-1]["number"] + 1
        base, ext = os.path.splitext(old["file"])
        base = re.sub(r" \(V\d+, from V\d+\)( \d+)?$", "", base)
        name, i = f"{base} (V{n}, from V{number}){ext}", 2
        while os.path.exists(os.path.join(folder, name)):
            name, i = f"{base} (V{n}, from V{number}) {i}{ext}", i + 1
        dest, tmp = os.path.join(folder, name), os.path.join(_root(folder), f".restore-{time.time_ns()}")
        h = hashlib.sha256()
        try:
            with open(obj, "rb") as src, open(tmp, "wb") as dst:
                while chunk := src.read(1 << 22):
                    h.update(chunk)
                    dst.write(chunk)
            if h.hexdigest() != old["sha256"]:
                raise AppError(f"The saved copy of version {number} is damaged, so it was not brought back.")
            os.rename(tmp, dest)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        st = os.stat(dest)
        record = {**old, "number": n, "kind": "restore", "from": int(number), "saved": time.time(),
                  "summary": f"Back to V{number}: {old['summary']}"[:200], "prompts": [], "changes": [], "resolved": [],
                  "madeBy": None, "file": name, "size": st.st_size, "mtime": st.st_mtime_ns}
        _write(folder, key, record)
        return dest, record


def verify(folder):
    """Re-read every saved copy. -> list of problems, empty when all is well."""
    bad, seen = [], {}
    for h in videos(folder):
        for v in h["versions"]:
            sha = v["sha256"]
            if sha not in seen:
                try:
                    with open(object_path(folder, sha), "rb") as f:
                        d = hashlib.sha256()
                        while chunk := f.read(1 << 22):
                            d.update(chunk)
                    seen[sha] = None if d.hexdigest() == sha else "is damaged"
                except FileNotFoundError:
                    seen[sha] = "is missing"
            if seen[sha]:
                bad.append(f"{h['title']} V{v['number']}: the saved copy {seen[sha]}")
    return bad


def stored_bytes(folder):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(os.path.join(_root(folder), "objects")) for f in fs)
