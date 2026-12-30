"""Review notes. Same files as Frame Notes, so existing notes open unchanged:
<video folder>/Review Notes/<video> - notes.json, .md, and a still per note."""
import base64, os, re, time, uuid
from .files import AppError, clock, lock, read_json, stem, write_atomic, write_json

DIR = "Review Notes"


def folder(video):
    return os.path.join(os.path.dirname(video), DIR)


def _base(video):
    """File name without extension. clip.mp4 and clip.mov must not share one notes file."""
    d, name = folder(video), os.path.basename(video)
    own, legacy = f"{name} - notes", f"{stem(video)} - notes"
    if os.path.exists(os.path.join(d, own + ".json")):
        return own
    try:
        other = read_json(os.path.join(d, legacy + ".json")).get("video")
    except (OSError, ValueError, AttributeError):
        return legacy
    taken = other and other.lower() != name.lower() and os.path.exists(os.path.join(os.path.dirname(video), other))
    return own if taken else legacy


def load(video):
    """-> (notes, damaged). A file that can't be read is reported, never treated as 'no notes'."""
    try:
        notes = read_json(os.path.join(folder(video), _base(video) + ".json"))["notes"]
        if not isinstance(notes, list) or not all(isinstance(n, dict) and "id" in n and "text" in n for n in notes):
            raise ValueError
        return notes, False
    except FileNotFoundError:
        return [], False
    except (ValueError, KeyError, TypeError):
        return [], True


def _markdown(video, notes, duration):
    left = sum(not n.get("done") for n in notes)
    lines = [f"# Review notes: {os.path.basename(video)}", "", f"Video file: `{video}`",
             f"Length: {clock(duration)} · Notes: {len(notes)} ({left} open) · Last saved: {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"Times are positions in THIS video file (minutes:seconds.tenths). Stills of each moment are in `{folder(video)}`.", ""]
    for n in notes:
        text = re.sub(r"\s*\n+\s*", " ", n["text"])
        line = f"- [{'x' if n.get('done') else ' '}] **{clock(n.get('seconds'))}** ({n.get('seconds')}s, id `{n['id']}`): {text}"
        if n.get("frame"):
            line += f" (still: `{n['frame']}`)"
        if n.get("fixedIn"):
            line += f" (fixed in V{n['fixedIn']})"
        lines.append(line)
    return "\n".join(lines) + "\n"


def change(video, edit, duration=None):
    """Read the newest notes, let edit(notes) change them, and save. Safe while Claude is saving too."""
    d = folder(video)
    with lock(os.path.join(d, ".lock")):
        base = _base(video)
        path = os.path.join(d, base + ".json")
        notes, damaged = load(video)
        if damaged:      # keep the unreadable file, so nothing in it is lost
            os.replace(path, os.path.join(d, f"{base}.damaged-{time.strftime('%Y%m%d-%H%M%S')}.json"))
        old = {}
        if not damaged and os.path.exists(path):
            old = read_json(path)
        edit(notes)
        notes.sort(key=lambda n: n.get("seconds") or 0)
        duration = duration or old.get("duration") or 0
        write_json(path, {**old, "video": os.path.basename(video), "path": video, "duration": duration, "notes": notes})
        write_atomic(os.path.join(d, base + ".md"), _markdown(video, notes, duration))
        return notes


def _find(notes, note_id):
    for n in notes:
        if n["id"] == note_id:
            return n
    raise AppError("That note isn't there any more.")


def add(video, text, seconds, frame=None, duration=None):
    text = (text or "").strip()
    if not text:
        raise AppError("Write something in the note first.")
    seconds = round(max(0.0, float(seconds)), 3)
    note = {"id": uuid.uuid4().hex[:8], "seconds": seconds, "time": clock(seconds), "text": text, "done": False,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "frame": None}
    if frame:
        name = f"{_base(video)[:-len(' - notes')]} - {clock(seconds).replace(':', 'm')}s"
        if os.path.exists(os.path.join(folder(video), name + ".jpg")):
            name += f" ({note['id']})"
        write_atomic(os.path.join(folder(video), name + ".jpg"), base64.b64decode(frame))
        note["frame"] = name + ".jpg"
    return change(video, lambda notes: notes.append(note), duration)


def update(video, note_id, text=None, done=None):
    def edit(notes):
        n = _find(notes, note_id)
        if text is not None and text.strip():
            n["text"] = text.strip()
        if done is not None:
            n["done"] = bool(done)
            if not done:
                n.pop("fixedIn", None)
    return change(video, edit)


def delete(video, note_id):
    return change(video, lambda notes: notes.remove(_find(notes, note_id)))


def resolve(video, ids, version):
    def edit(notes):
        for n in notes:
            if n["id"] in ids:
                n["done"], n["fixedIn"] = True, version
    return change(video, edit)
