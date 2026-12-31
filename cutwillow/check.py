"""Does the video agree with the list of changes? Compares a version with the one it was made from, using FFmpeg.

It looks at small pictures and the loudness of the sound, four times a second. It can say that something changed
at a moment, not whether the change is good. Very small changes can be missed."""
import array, contextlib, math, mmap, operator, os, shutil, subprocess, sys, tempfile, threading
from . import history
from .files import AppError, lock, probe, read_json, tool, write_json

FORMAT = 2            # raise it when the comparing changes, so old results are made again
RATE = 4              # looks per second at the new video
FINE = 3              # times as many at the older one, so a moment can be found between two looks
W, H = 64, 36         # size of the small pictures
FRAME = W * H * 3
CLEAR = 24            # how far apart two spots must be (of 255) to count as different
SPOTS = 12            # how many color values must differ, of the 6,912 in a small picture
FAINT = 2.5           # or this much on average over the whole picture, such as warmer colors
LOUDER = 3.0          # decibels
HZ = 12000
QUIET = -55.0         # anything below this counts as silence
EDGE = 1.0            # seconds around a listed change that belong to it
MOST = 12             # unlisted changes to show
LOW = {"creationflags": 0x08000000 | 0x00004000} if sys.platform == "win32" else {}      # no window, and other programs go first


def ready():
    return bool(tool("ffmpeg"))


def _read(video, picture, sound, rate):
    """Small pictures and plain sound of a video, written into two temporary files. Nothing but this file may be opened."""
    start = [tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-i", os.path.abspath(video)]
    # round=up takes the picture that is on screen at each moment; the default takes one a little later, at a slow rate much later
    see = ["-map", "0:V:0", "-vf", f"fps={rate}:round=up,scale={W}:{H}:flags=area,format=rgb24", "-f", "rawvideo", "-y", picture]
    hear = ["-map", "0:a:0?", "-ac", "1", "-ar", str(HZ), "-af", "aresample=async=1:first_pts=0", "-f", "s16le", "-y", sound]
    try:
        r = subprocess.run([*start, *see], stdin=subprocess.DEVNULL, capture_output=True, **LOW)
        # A video without sound, or with sound that can't be read, is still worth looking at.
        subprocess.run([*start, *hear], stdin=subprocess.DEVNULL, capture_output=True, **LOW)
    except OSError:
        r = None
    if r is None or not os.path.isfile(picture) or os.path.getsize(picture) < FRAME:
        raise AppError("The two versions couldn't be compared, because one of them can't be read.")


def _loudness(path):
    """Decibels of the quarter second that starts at each fine step: of everything, and of the high sounds alone."""
    power, step = [], HZ // (RATE * FINE)
    if os.path.isfile(path):
        with open(path, "rb") as f:
            while len(data := f.read(step * 2)) == step * 2:
                x = array.array("h", data)
                y = array.array("i", map(operator.sub, x[1:], x))
                power.append([sum(map(operator.mul, z, z)) / step / 32768 ** 2 for z in (x, y)])
    return [tuple(max(QUIET, 10 * math.log10(sum(p) / FINE + 1e-12)) for p in zip(*power[i:i + FINE])) for i in range(len(power))]


class _Pictures:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.map = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        self.count = len(self.map) // FRAME

    def __getitem__(self, i):
        i = min(max(i, 0), self.count - 1)
        return self.map[i * FRAME:(i + 1) * FRAME]

    def close(self):
        self.map.close()


def _spread(x, pick):
    """Each spot becomes the largest (or smallest) of itself and its neighbors."""
    x = bytes(map(pick, x, x[3:] + x[-3:], x[:3] + x[:-3]))
    row = W * 3
    return bytes(map(pick, x, x[row:] + x[-row:], x[:row] + x[:-row]))


def _differs(new, old, j):
    """Is this picture different from the older video around moment j? A spot only counts when nothing like it was
    there or right beside it a moment before or after. So things that move, a shaking camera, another frame rate and
    cuts that don't fall exactly on one of our moments aren't mistaken for changes."""
    near = []
    for k in (0, -1, 1, -2, 2):
        x = old[j + k]
        gap = list(map(abs, map(operator.sub, new, x)))
        if max(gap) <= CLEAR and sum(gap) <= FAINT * FRAME:
            return any(abs(p) > FAINT for p in _tint(new, x))
        near.append(x)
    tint, tints = _tint(new), [_tint(x) for x in near]
    if any(t < min(o) - FAINT or t > max(o) + FAINT for t, o in zip(tint, zip(*tints))):
        return True
    lo, hi = _spread(bytes(map(min, *near)), min), _spread(bytes(map(max, *near)), max)
    return sum(x < a - CLEAR or x > b + CLEAR for x, a, b in zip(new, lo, hi)) >= SPOTS


def _tint(x, y=None):
    """The average red, green and blue of a picture, or how far they are from another picture's."""
    mine = [sum(x[c::3]) / (W * H) for c in range(3)]
    return mine if y is None else list(map(operator.sub, mine, _tint(y)))


def _sounds_different(new, i, old, j):
    a = new[i] if i < len(new) else (QUIET, QUIET)
    around = [old[k] if 0 <= k < len(old) else (QUIET, QUIET) for k in range(j - 2, j + 3)]
    return any(x < min(b) - LOUDER or x > max(b) + LOUDER for x, b in zip(a, zip(*around)))


def _runs(flags, join, least):
    """Stretches of True as [first, last + 1]; short gaps are closed, and very short ones dropped."""
    out = []
    for i, on in enumerate(flags):
        if on:
            if out and i - out[-1][1] <= join:
                out[-1][1] = i + 1
            else:
                out.append([i, i + 1])
    return [r for r in out if r[1] - r[0] >= least]


def _belongs_beside(run, e, edits):
    """Is this stretch only the end of the listed change before e, or the start of the one after it? Then it doesn't
    show that e happened. When it reaches well into e, or nothing else is listed there, it does."""
    x, y = run[0] / RATE, run[1] / RATE
    start, end = e["start"], e["end"]
    reach = max(0.5, min(EDGE, (end - start) / 2))
    for o in edits:
        if o is e or "start" not in o or o.get("shift") or not (x <= o["end"] and y > o["start"]):
            continue
        if o["start"] < start and o["end"] <= start + 0.25 and x < start - 0.25 and y < start + reach:
            return True
        if o["start"] > start and o["start"] >= end - 0.25 and y > end + 0.25:
            if x > end - reach if end - start >= 1 else abs(x - o["start"]) < abs(x - start):
                return True
    return False


def compare(older, newer, edits):
    """-> {changes: [{state, kind?, total?} per edit], extra: [{kind, start, end} or {kind: 'length', seconds}], more}
    state: seen, unseen, length (the length agrees), off (it doesn't) or none (no time was given)."""
    size = sum((probe(x).get("duration") or 0) * r for x, r in ((older, RATE * FINE), (newer, RATE))) * FRAME
    if shutil.disk_usage(tempfile.gettempdir()).free < size + history.SPARE:
        raise AppError(f"Not enough disk space: comparing these versions needs about {size / 1e9:.1f} GB for a moment.")
    placed = sorted((e for e in edits if e.get("shift") and "start" in e), key=lambda e: e["start"])
    with tempfile.TemporaryDirectory(prefix="cutwillow-", ignore_cleanup_errors=True) as d:
        names = [[os.path.join(d, f"{who}.{what}") for what in ("rgb", "pcm")] for who in ("old", "new")]
        failed = []

        def work(video, to, rate):
            try:
                _read(video, *to, rate)
            except AppError as e:
                failed.append(e)
        jobs = [threading.Thread(target=work, args=x) for x in ((older, names[0], RATE * FINE), (newer, names[1], RATE))]
        [t.start() for t in jobs]
        [t.join() for t in jobs]
        if failed:
            raise failed[0]
        sound_old, sound_new = _loudness(names[0][1]), _loudness(names[1][1])
        with contextlib.closing(_Pictures(names[0][0])) as a, contextlib.closing(_Pictures(names[1][0])) as b:
            lengths = [probe(older).get("duration") or a.count / RATE / FINE, probe(newer).get("duration") or b.count / RATE]
            total, told = lengths[1] - lengths[0], sum(e["shift"] for e in placed)
            missing = total - told if abs(total - told) > 0.5 else 0
            small = 0 if missing else total - told      # "cut 3s" is often 2.9 or 3.1
            if len(placed) == 1:
                placed, small = [{**placed[0], "shift": placed[0]["shift"] + small}], 0

            def places(t):
                """Where this moment was in the older video, most likely first. None: inside something that was added."""
                off, out = 0.0, []
                for e in placed:
                    if t < e["start"]:
                        break
                    if e["shift"] > 0 and t < e["start"] + e["shift"]:
                        return None
                    off -= e["shift"]
                out.append(off)
                for e in placed:      # the place of a cut is often rounded, or a little off
                    if abs(t - e["start"]) <= 3:
                        out += [off + e["shift"], off - e["shift"]]
                if small:
                    out += [x - small for x in out]
                if missing:      # something was cut or added that the list doesn't mention, or a listed cut didn't happen
                    out += [off - missing, -total, 0.0]
                return list(dict.fromkeys(round(x, 3) for x in out))

            seen, heard, moved, used = [], [], None, 0.0
            for i in range(b.count):
                t = i / RATE
                options = places(t)
                if options is None:
                    seen.append(False)
                    heard.append(False)
                    continue
                new, found = b[i], None
                for off in sorted(options, key=lambda o: o != used):      # stay with what fitted a moment ago
                    j = round((t + off) * RATE * FINE)
                    if -FINE <= j < a.count + FINE and not _differs(new, a, j):
                        found = off
                        break
                if found is None:
                    used = options[0]
                else:
                    used = found
                    if missing and found != options[0] and moved is None:
                        moved = t
                seen.append(found is None)
                heard.append(_sounds_different(sound_new, i * FINE, sound_old, round((t + used) * RATE * FINE)))
        see, hear = _runs(seen, 4, 2), _runs(heard, 4, 4)

        changes, owned = [], []
        for e in edits:
            if "start" not in e:
                changes.append({"state": "none"})
                continue
            start, end = e["start"], max(e["end"], e["start"] + max(0, e.get("shift") or 0))
            owned.append((start - EDGE, end + EDGE))
            if e.get("shift"):
                changes.append({"state": "off" if missing else "length", "total": round(total, 1)})
                continue
            pad = EDGE if end - start < 1 else 0.25
            mine = [(k, r) for k, runs in (("picture", see), ("sound", hear)) for r in runs
                    if r[0] / RATE < end + pad and r[1] / RATE > start - pad and not _belongs_beside(r, e, edits)]
            changes.append({"state": "seen", "kind": mine[0][0]} if mine else {"state": "unseen"})
            if end - start < 1:      # only a moment was given: the whole change that begins there is the one it means
                owned += [(x / RATE - EDGE, y / RATE + EDGE) for _, (x, y) in mine]
        extra = []
        for kind, runs in (("picture", see), ("sound", hear)):
            free = [any(x <= i < y for x, y in runs) and not any(p <= i / RATE < q for p, q in owned) for i in range(len(seen))]
            for x, y in _runs(free, 4, 3):
                if kind == "sound" and any(k["start"] < y / RATE and k["end"] > x / RATE for k in extra if k["kind"] == "picture"):
                    continue      # one change, already listed
                extra.append({"kind": kind, "start": x / RATE, "end": min(y / RATE, round(lengths[1], 3))})
        more = max(0, len(extra) - MOST)
        extra = sorted(sorted(extra, key=lambda x: x["start"] - x["end"])[:MOST], key=lambda x: x["start"])
        if missing and not placed:      # otherwise the listed cuts already say that the lengths don't agree
            extra.insert(0, {"kind": "length", "seconds": round(missing, 1), **({"start": moved, "end": moved} if moved is not None else {})})
        return {"changes": changes, "extra": extra, "more": more}


def _path(folder, key, number):
    return os.path.join(os.path.dirname(history._versions_dir(folder, key)), "checks", f"{int(number):04d}.json")


def _pair(folder, key, number):
    """The version, and the one it was made from. -> (version, older or None)"""
    past = history.versions(folder, key)
    v = next((v for v in past if v["number"] == int(number)), None)
    if not v:
        raise AppError(f"There is no version {number}.")
    line = history.chain(past, v["number"])
    older = next((x for x in past if len(line) > 1 and x["number"] == line[1]), None)
    return v, None if v["kind"] == "restore" else older


def saved(folder, key, number):
    """What an earlier check found, or None."""
    v, older = _pair(folder, key, number)
    try:
        r = read_json(_path(folder, key, number))
        if older and (r["format"], r["old"], r["new"]) == (FORMAT, older["sha256"], v["sha256"]) and len(r["changes"]) == len(history.edits(v)):
            return r
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def possible(folder, key, number):
    return _pair(folder, key, number)[1] is not None


def check(folder, key, number):
    """Compare a version with the one it was made from. The answer is kept, because versions never change."""
    if done := saved(folder, key, number):
        return done
    v, older = _pair(folder, key, number)
    if not older:
        raise AppError(f"V{number} has no earlier version to compare with.")
    if not ready():
        raise AppError("Comparing versions needs FFmpeg, which isn't on this computer.")
    paths = [history.object_path(folder, x["sha256"]) for x in (older, v)]
    if not all(os.path.isfile(p) for p in paths):
        raise AppError("The saved copy of one of these versions is missing.")
    edits = history.edits(v)
    if older["sha256"] == v["sha256"]:      # only project files changed
        r = {"changes": [{"state": "unseen" if "start" in e else "none"} for e in edits], "extra": [], "more": 0}
    else:
        r = compare(*paths, edits)
    r = {"format": FORMAT, "against": older["number"], "old": older["sha256"], "new": v["sha256"], **r}
    with lock(os.path.join(history._root(folder), "lock"), wait=600):
        write_json(_path(folder, key, number), r)
    return r


def words(result, edits):
    """The result as lines of text, for an assistant."""
    from .files import clock
    say = {"seen": "change found", "unseen": "NO CHANGE FOUND", "length": "length agrees", "off": "LENGTH DOESN'T AGREE", "none": "not checked, no time given"}
    out = [f"{say[c['state']]}: {e['text']}" for c, e in zip(result["changes"], edits)]
    for x in result["extra"]:
        if x["kind"] == "length":
            out.append(f"NOT LISTED: the video is {abs(x['seconds'])}s {'shorter' if x['seconds'] < 0 else 'longer'} than the changes add up to" + (f", from about {clock(x['start'])}" if "start" in x else ""))
        else:
            out.append(f"NOT LISTED: the {x['kind']} changed at {clock(x['start'])}-{clock(x['end'])}")
    return out + ([f"and {result['more']} more places"] if result["more"] else [])


class Queue:
    """Checks that the window asked for, one at a time in the background."""
    def __init__(self):
        self.lock, self.turn, self.now, self.failed = threading.Lock(), threading.Lock(), set(), {}

    def ask(self, folder, key, number):
        """-> {state: done, ...result} or {state: working}, none (nothing to compare) or failed"""
        if not possible(folder, key, number):
            return {"state": "none"}
        if r := saved(folder, key, number):
            return {"state": "done", **r}
        if not ready():
            return {"state": "none"}
        me = (os.path.normcase(folder), key, int(number))
        with self.lock:
            if me in self.failed:
                return {"state": "failed", "why": self.failed[me]}
            if me not in self.now:
                self.now.add(me)
                threading.Thread(target=self._run, args=(me, folder, key, number), daemon=True).start()
        return {"state": "working"}

    def _run(self, me, folder, key, number):
        why = None
        try:
            with self.turn:
                check(folder, key, number)
        except AppError as e:
            why = str(e)
        except Exception:      # an answer is always given: the window must not wait forever
            why = "The two versions couldn't be compared."
        with self.lock:
            self.now.discard(me)
            if why:
                self.failed[me] = why
