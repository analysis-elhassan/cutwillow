"""Does the video agree with the list of changes? Compares a version with the one it was made from, using FFmpeg.

It looks at the picture and the loudness of the sound, four times a second. The picture is compared twice: a tiny copy
shows what changed, moved or was cut, and a sharper one finds small changes in things that stay still, such as a price.
It can say that something changed at a moment, not whether the change is good. Tiny words can still be missed."""
import array, collections, contextlib, math, mmap, operator, os, shutil, subprocess, sys, tempfile, threading
from . import history
from .files import AppError, lock, probe, read_json, tool, write_json

FORMAT = 4            # raise it when the comparing changes, so old results are made again
RATE = 4              # looks per second at the new video
FINE = 3              # times as many at the older one, so a moment can be found between two looks
W, H = 64, 36         # size of the small pictures
FRAME = W * H * 3
CLEAR = 24            # how far apart two spots must be (of 255) to count as different
SPOTS = 12            # how many color values must differ, of the 6,912 in a small picture
FAINT = 2.5           # or this much on average over the whole picture, such as warmer colors
AREA = 10             # how far the average color of an area (an eighth of the width) may be off when nothing may change
LOUDER = 3.0          # decibels
HZ = 12000
QUIET = -55.0         # anything below this counts as silence
EDGE = 1.0            # seconds around a listed change that belong to it
SHARP = 480           # the longer side of the sharper pictures, which are gray; the shorter one is 270
CHANGED = 44          # how much lighter or darker a spot must be there to count as different
STILL = 16            # and how little it may change by itself in half a second
PATCH = 6             # spots of a small change, close together
NEAR = 12             # sharper pictures to keep in mind before and after a moment
MOST = 12             # unlisted changes to show
LOW = {"creationflags": 0x08000000 | 0x00004000} if sys.platform == "win32" else {}      # no window, and other programs go first


def ready():
    return bool(tool("ffmpeg"))


def _read(video, picture, sound, sharp, rate, size, part=()):
    """Small pictures, sharper pictures and plain sound of a video, written into temporary files. Nothing but this
    file may be opened. part: (where to begin, how many seconds), or nothing for the whole video."""
    first, lasting = (["-ss", f"{part[0]:.3f}"], ["-t", f"{part[1]:.3f}"]) if part else ([], [])
    start = [tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file", *first, *lasting, "-i", os.path.abspath(video)]
    # round=up takes the picture that is on screen at each moment; the default takes one a little later, at a slow rate much later
    see = ["-map", "0:V:0", "-vf", f"fps={rate}:round=up,scale={W}:{H}:flags=area,format=rgb24", "-f", "rawvideo", "-y", picture,
           # The last two bits are only noise, and take the most space.
           "-map", "0:V:0", "-vf", f"fps={RATE}:round=up,scale={size[0]}:{size[1]}:flags=area,format=gray,lutyuv=y='bitand(val,252)'",
           "-c:v", "ffv1", "-f", "nut", "-y", sharp]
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


def _recolored(new, old, j):
    """Stricter, for a part that must stay exactly the same: did the color of some areas change, such as a shirt that lost its blue?"""
    def areas(x):
        rows = [[sum(x[(y * W + k) * 3 + c:(y * W + k + 8) * 3:3]) for k in range(0, W, 8) for c in range(3)] for y in range(H)]
        return [sum(n) / 48 for i in range(0, H, 6) for n in zip(*rows[i:i + 6])]
    mine = areas(new)
    return all(sum(abs(p - q) > AREA for p, q in zip(mine, areas(old[j + k]))) >= 3 for k in (0, -1, 1, -2, 2))


def _tint(x, y=None):
    """The average red, green and blue of a picture, or how far they are from another picture's."""
    mine = [sum(x[c::3]) / (W * H) for c in range(3)]
    return mine if y is None else list(map(operator.sub, mine, _tint(y)))


class _Sharp:
    """The sharper pictures of a video, read in order. Every picture is one large number with a byte for each spot, so
    that a whole picture is compared at once: a spot is 0 to 127, and the top bit of its byte is free for answers."""
    def __init__(self, path, size):
        self.size, self.kept, self.next, self.ended = size[0] * size[1], collections.OrderedDict(), 0, False
        self.low = int.from_bytes(b"\x7f" * self.size, "little")
        self.run = subprocess.Popen([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", path, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **LOW)

    def __getitem__(self, i):
        """The picture at this place (the last one, after the end), or None when it was too long ago."""
        i = max(i, 0)
        while self.next <= i and not self.ended:
            data = self.run.stdout.read(self.size)
            if len(data) < self.size:
                self.ended = True
                break
            self.kept[self.next] = int.from_bytes(data, "little") >> 1 & self.low
            self.next += 1
            if len(self.kept) > 2 * NEAR + 4:
                self.kept.popitem(last=False)
        return self.kept.get(min(i, self.next - 1))

    def close(self):
        self.run.kill()
        self.run.stdout.close()
        self.run.wait()


class _Small:
    """Finds small changes in things that stay still, such as another price or word."""
    def __init__(self, new, old, size):
        self.new, self.old, (self.w, self.h) = new, old, size
        self.i, self.before, self.now = -1, 0, 0
        self.ones = int.from_bytes(b"\1" * (self.w * self.h), "little")
        self.top, self.low, self.six = self.ones * 128, self.ones * 127, self.ones * 63

    def above(self, x, y, by):
        """The top bit of every spot where x is at least this much more than y."""
        d = (x | self.top) - y
        return d & ((d & self.low) + self.ones * (128 - by)) & self.top

    def ends(self, pictures):
        """The darkest and the lightest that each spot was."""
        lo = hi = pictures[0]
        for x in pictures[1:]:
            if x != lo or x != hi:
                f = (lo | self.top) - x & self.top
                lo ^= (lo ^ x) & (f - (f >> 7))
                f = (x | self.top) - hi & self.top
                hi ^= (hi ^ x) & (f - (f >> 7))
        return lo, hi

    def spread(self, lo, hi):
        """The same, but half a spot in every direction counts too: a copy of another size, or a softer one, isn't a change."""
        def around(x):
            for n in (8, self.w * 8):
                for y in (x << n & self.low, x >> n):
                    yield (x & y) + ((x ^ y) >> 1 & self.six)
        return self.ends([lo, *around(lo)])[0], self.ends([hi, *around(hi)])[1]

    def keep(self, i, spots):
        """The spots of the look before. A real change stays in its place; the traces of something that moves don't."""
        if i != self.i:
            self.before, self.now, self.i = self.now if i == self.i + 1 else 0, 0, i
        self.now |= spots
        return self.before

    def differs(self, i, at):
        """Did something that stands still change at look i, compared with this moment of the older video (in looks)?"""
        new = [self.new[k] for k in (i - 1, i, i + 1)]
        old = [self.old[k] for k in range(math.floor(at + 0.01) - 1, math.ceil(at - 0.01) + 2)]
        if None in new or None in old:
            return False
        x, y, far = new[1], old[1 if at % 1 < 0.5 else 2], CHANGED // 2
        if not self.above(x, y, far) | self.above(y, x, far):
            return False
        a, b = self.ends(old), self.ends(new)
        still = self.top & ~(self.above(a[1], a[0], STILL // 2) & self.above(b[1], b[0], STILL // 2))
        a, b = self.spread(*a), self.spread(*b)
        spots = still & (self.above(x, a[1], far) & self.above(b[0], y, 1) | self.above(a[0], x, far) & self.above(y, b[1], 1))
        spots &= self.keep(i, spots)
        if spots.bit_count() < PATCH:
            return False
        tiles, rows = collections.Counter(), spots.to_bytes(self.w * self.h, "little")
        k = rows.find(128)
        while k >= 0:
            tiles[k // self.w // 12, k % self.w // 12] += 1
            k = rows.find(128, k + 1)
        return any(sum(tiles.get((r + p, c + q), 0) for p in (0, 1) for q in (0, 1)) >= PATCH for r0, c0 in tiles for r in (r0 - 1, r0) for c in (c0 - 1, c0))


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


def compare(older, newer, edits, part=None):
    """-> {changes: [{state, kind?, total?} per edit], extra: [{kind, start, end} or {kind: 'length', seconds}], more}
    state: seen, unseen, added (it lies inside a part that is new, so there is nothing to compare it with), length (the length agrees), off (it doesn't) or none (no time was given).
    part: compare only some seconds, [where they begin in the older one, in the newer one, how many]. Times count from there."""
    facts = [{**probe(x), **({"duration": part[2]} if part else {})} for x in (older, newer)]
    tall = (facts[1].get("height") or 0) > (facts[1].get("width") or 0)
    sharp = (270, SHARP) if tall else (SHARP, 270)
    size = sum((x.get("duration") or 0) * (r * FRAME + RATE * sharp[0] * sharp[1] / 4) for x, r in zip(facts, (RATE * FINE, RATE)))
    if shutil.disk_usage(tempfile.gettempdir()).free < size + history.SPARE:
        raise AppError(f"Not enough disk space: comparing these versions needs about {size / 1e9:.1f} GB for a moment.")
    placed = sorted((e for e in edits if e.get("shift") and "start" in e), key=lambda e: e["start"])
    with tempfile.TemporaryDirectory(prefix="cutwillow-", ignore_cleanup_errors=True) as d:
        names = [[os.path.join(d, f"{who}.{what}") for what in ("rgb", "pcm", "nut")] for who in ("old", "new")]
        failed = []

        def work(video, to, rate, since=0):
            try:
                _read(video, *to, rate, sharp, (since, part[2]) if part else ())
            except AppError as e:
                failed.append(e)
        jobs = [threading.Thread(target=work, args=x) for x in ((older, names[0], RATE * FINE, *(part or ())[:1]), (newer, names[1], RATE, *(part or ())[1:2]))]
        [t.start() for t in jobs]
        [t.join() for t in jobs]
        if failed:
            raise failed[0]
        sound_old, sound_new = _loudness(names[0][1]), _loudness(names[1][1])
        with contextlib.closing(_Pictures(names[0][0])) as a, contextlib.closing(_Pictures(names[1][0])) as b, \
                contextlib.closing(_Sharp(names[0][2], sharp)) as was, contextlib.closing(_Sharp(names[1][2], sharp)) as now:
            fine = _Small(now, was, sharp)
            lengths = [facts[0].get("duration") or a.count / RATE / FINE, facts[1].get("duration") or b.count / RATE]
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
                new, found, alike = b[i], None, None
                for off in sorted(options, key=lambda o: o != used):      # stay with what fitted a moment ago
                    if alike is not None and abs(off - alike) * RATE > NEAR:
                        continue      # a small change is no reason to look for a cut far away
                    j = round((t + off) * RATE * FINE)
                    if -FINE <= j < a.count + FINE and not _differs(new, a, j) and not (part and _recolored(new, a, j)):
                        if fine.differs(i, (t + off) * RATE):
                            alike = off if alike is None else alike
                            continue
                        found = off
                        break
                if found is None:
                    used = options[0] if alike is None else alike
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
            if any(p["shift"] > 0 and start >= p["start"] - 0.25 and end <= p["start"] + p["shift"] + 0.25 for p in placed):
                changes.append({"state": "added"})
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
    v, older = _pair(folder, key, number)
    return older is not None and not v.get("tool")      # what Cutwillow changed itself needs no check


def check(folder, key, number):
    """Compare a version with the one it was made from. The answer is kept, because versions never change."""
    if done := saved(folder, key, number):
        return done
    v, older = _pair(folder, key, number)
    if not older:
        raise AppError(f"V{number} has no earlier version to compare with.")
    if v.get("tool"):
        raise AppError(f"Cutwillow made V{number} itself, by cutting silences. There is no list from an assistant to check.")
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
    say = {"seen": "change found", "unseen": "NO CHANGE FOUND", "length": "length agrees", "off": "LENGTH DOESN'T AGREE", "none": "not checked, no time given", "added": "not checked, it is in a part that was added"}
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
