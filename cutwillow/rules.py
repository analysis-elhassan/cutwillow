"""Rules a person writes once for a video. They go to the assistant with every request, and three kinds are checked in every
new version on this computer: a logo that is always there, an ending that stays the same, and a longest length.

<folder>/.cutwillow/videos/<key>/rules.json keeps them, and checks/0002-rules.json what was found; that is made again when missing.
rule-sets.json, with the settings of Cutwillow, keeps the sets that a person named, for use on any video. A video has its own
copy of the rules; its `set` says where they came from, and a change on that video goes into the set too.

A logo is learned from the place the person draws a box around: the edges in it that stay the same while the picture behind
them moves. Every quarter second, those edges must be there again. So a logo that is faded or cut off in part can still
count as there, and one that can't be told from the picture behind it counts as not seen."""
import base64, contextlib, math, operator, os, re, struct, subprocess, threading, time, uuid
from . import check as checking, history
from .files import AppError, clock, data_dir, lock, probe, read_json, tool, write_json
from .project import SECRET_TEXT

FORMAT = 1            # raise it when the checking changes, so old results are made again
KINDS = ("logo", "ending", "length", "tell")
MOST = 20             # rules for one video
RATE = 4              # looks per second
GRID = 96             # the longer side of the box around a logo, in spots
PAD = 4               # spots around it
REACH = 3             # spots that a logo may be off, as after making the video smaller
AROUND = 20           # seconds before and after the chosen moment to learn from
STRONG = 20           # an edge, in steps of brightness
LEAST, ENOUGH = 40, 1500      # edges that a logo needs, and that are compared
THERE, SURE = 0.5, 0.75       # how much the edges must agree, and when there is no need to look further
ENDING = (1, 30)      # seconds


def ready():
    return bool(tool("ffmpeg") and tool("ffprobe"))


def _path(folder, key):
    return os.path.join(os.path.dirname(history._versions_dir(folder, key)), "rules.json")


def _load(folder, key):
    """-> {rules: [...], fine: {version: [ids]}, paused: whether the person switched them all off for now, set: the id of the set they belong to, or None}"""
    try:
        d = read_json(_path(folder, key))
    except FileNotFoundError:
        return {"rules": [], "fine": {}, "paused": False, "set": None}
    except ValueError:
        raise AppError(f"The rules of this video can't be read. They are in {_path(folder, key)}.")
    return {"rules": [r for r in d.get("rules", []) if r.get("kind") in KINDS], "fine": d.get("fine", {}), "paused": d.get("paused") is True, "set": d.get("set")}


@contextlib.contextmanager
def _change(folder, key):
    with lock(os.path.join(history._root(folder), "lock"), wait=600):
        d = _load(folder, key)
        yield d
        write_json(_path(folder, key), {"format": 1, **d})


def rules(folder, key):
    """The rules that hold now: none while they are switched off."""
    d = _load(folder, key)
    return [] if d["paused"] else d["rules"]


def pause(folder, key, paused):
    """All rules off, without losing them, or on again."""
    with _change(folder, key) as d:
        d["paused"] = bool(paused)


def _long(s):
    """30 -> 30 seconds, 90 -> 1:30"""
    return f"{s:g} second{'' if s == 1 else 's'}" if s < 60 else f"{int(s) // 60}:{int(s) % 60:02d}"


def words(r):
    """-> (the rule for the person, a second line, the rule for the assistant)"""
    v = f"V{r['version']}"
    if r["kind"] == "logo":
        x, y, w, h = r["box"]
        a, b = r.get("skip") or (0, 0)
        when = " and ".join(t for t in (f"from {_long(a)} after the start" if a else "", f"until {_long(b)} before the end" if b else "") if t)
        return "My logo is always there", (when[:1].upper() + when[1:] if when else "From start to end") + f", in the place it has in {v}", \
            (f"My logo must always be there, {when or 'from start to end'}, unchanged and in the same place as in {v}: "
             f"{x * 100:.0f}% to {(x + w) * 100:.0f}% across, {y * 100:.0f}% to {(y + h) * 100:.0f}% down.")
    if r["kind"] == "ending":
        return "Keep my ending", f"The last {_long(r['seconds'])} stay as they are in {v}", \
            f"Don't change the last {_long(r['seconds'])}: picture and sound must stay exactly as they are in {v}."
    if r["kind"] == "length":
        return f"Never longer than {_long(r['seconds'])}", "", f"The video must never be longer than {_long(r['seconds'])}."
    return r["text"], "", r["text"]


def shown(folder, key, paused=False):
    """The rules for the window and the assistant, without what was learned. paused: also when they are switched off"""
    d = _load(folder, key)
    out = [{**{k: r[k] for k in ("id", "kind", "version", "box", "seconds") if k in r}, **dict(zip(("title", "small", "ask"), words(r)))} for r in d["rules"] if paused or not d["paused"]]
    return {"rules": out, "fine": d["fine"], "paused": d["paused"], "set": d["set"]}


def add(folder, key, kind, number=None, text=None, seconds=None, box=None, at=0):
    """A new rule. number: the version it is made on; older versions aren't held to it."""
    if kind not in KINDS:
        raise AppError("That isn't a kind of rule.")
    v = history.version(folder, key, number or history.versions(folder, key)[-1]["number"])
    r = {"id": uuid.uuid4().hex[:8], "kind": kind, "version": v["number"], "added": time.time()}
    if kind == "tell":
        r["text"] = re.sub(r"\s+", " ", str(text or "")).strip()[:300]
        if not r["text"]:
            raise AppError("Write the rule first.")
        if SECRET_TEXT.search(r["text"].encode("utf-8", "replace")):
            raise AppError("The text seems to contain a password or key. Take it out, then save again.")
    elif not ready():
        raise AppError("Checking this rule needs FFmpeg, which isn't on this computer.")
    if kind in ("ending", "length"):
        try:
            r["seconds"] = round(float(seconds), 1)
        except (TypeError, ValueError):
            r["seconds"] = 0
        low, high = ENDING if kind == "ending" else (1, 24 * 3600)
        if not low <= r["seconds"] <= high:
            raise AppError(f"Choose from {low} to {high} seconds." if kind == "ending" else "Choose a length of at least 1 second.")
        if kind == "ending" and r["seconds"] > _end(_kept(folder, v)):
            raise AppError("This video is shorter than that.")
    if kind == "logo":
        r["box"] = _box(box)
        r["learned"], r["shape"] = _learn(_kept(folder, v), r["box"], float(at or 0)), _wide(_kept(folder, v))
    with _change(folder, key) as d:
        if len(d["rules"]) >= MOST:
            raise AppError(f"A video can have up to {MOST} rules. Remove one first.")
        _put(d["rules"], r)
        mine = d["set"]
    _in_set(mine, lambda s: _put(s["rules"], _bare(r)))
    return r


def _put(rules, r):
    if r["kind"] in ("ending", "length"):      # there is one of each
        rules[:] = [x for x in rules if x["kind"] != r["kind"]]
    rules.append(r)


def _change_one(folder, key, id, run):
    with _change(folder, key) as d:
        r = next((r for r in d["rules"] if r["id"] == id), None)
        if not r:
            raise AppError("That rule isn't there any more.")
        run(d, r)
        return r, d["set"]


def remove(folder, key, id):
    r, mine = _change_one(folder, key, id, lambda d, r: d["rules"].remove(r))
    one = r["kind"] in ("ending", "length")      # it can have another number in the set by now
    _in_set(mine, lambda s: s.update(rules=[x for x in s["rules"] if x["id"] != id and not (one and x["kind"] == r["kind"])]))


def fine(folder, key, id, number, on=True):
    """The person accepts what a version did, for that version only."""
    n = str(history.version(folder, key, number)["number"])

    def run(d, r):
        d["fine"][n] = [x for x in d["fine"].get(n, []) if x != id] + ([id] if on else [])
    _change_one(folder, key, id, run)


def keep_ending(folder, key, id, number):
    """From now on, the ending of this version is the one to keep."""
    n = history.version(folder, key, number)["number"]

    def run(d, r):
        if r["kind"] != "ending":
            raise AppError("That rule isn't about the ending.")
        r["version"] = n
    _change_one(folder, key, id, run)


def carry(folder, key, to, new_key):
    """A separate video keeps the rules. Its first version is the one to go by from then on."""
    d = _load(folder, key)
    if d["rules"]:
        write_json(_path(to, new_key), {"format": 1, "rules": [{**r, "version": 1} for r in d["rules"]], "fine": {}, "paused": d["paused"], "set": d["set"]})


# ---------- sets: the same rules for every video of one kind

def _sets_path():
    return os.path.join(data_dir(), "rule-sets.json")


def _sets():
    try:
        return read_json(_sets_path())["sets"]
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError):
        raise AppError(f"Your sets of rules can't be read. They are in {_sets_path()}. Nothing in it was changed.")


@contextlib.contextmanager
def _change_sets():
    with lock(_sets_path() + ".lock"):
        now = _sets()
        yield now
        write_json(_sets_path(), {"format": 1, "sets": now})


def _in_set(id, run):
    """Change one set. One that was removed is left alone."""
    if id and any(s["id"] == id for s in _sets()):
        with _change_sets() as now:
            for s in now:
                if s["id"] == id:
                    run(s)


def _bare(r):
    """A rule without what belongs to one video."""
    return {k: x for k, x in r.items() if k not in ("version", "skip")}


def sets():
    """For the window: [{id, name, small, logos}]"""
    out = []
    for s in _sets():
        kinds = [r["kind"] for r in s["rules"]]
        long, tell = next((r["seconds"] for r in s["rules"] if r["kind"] == "length"), None), kinds.count("tell")
        what = ["logo"] * ("logo" in kinds) + ["ending"] * ("ending" in kinds) + ([f"at most {_long(long)}"] if long else []) + [f"{tell} of your own"] * bool(tell)
        small = ", ".join(what) or "no rules yet"
        out.append({"id": s["id"], "name": s["name"], "small": small[0].upper() + small[1:], "logos": kinds.count("logo")})
    return out


def _name(name, now, me=None):
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:40]
    if not name:
        raise AppError("Give the set a name.")
    if any(s["name"].lower() == name.lower() and s["id"] != me for s in now):
        raise AppError(f"You already have a set called '{name}'. Choose another name.")
    return name


def new_set(folder, key, name, copy=True):
    """A new set for this video. copy: it starts with the rules that the video has now; otherwise both start empty."""
    with _change(folder, key) as d, _change_sets() as now:
        s = {"id": uuid.uuid4().hex[:8], "name": _name(name, now), "rules": [_bare(r) for r in d["rules"]] if copy else []}
        now.append(s)
        d["set"] = s["id"]
        if not copy:
            d["rules"] = []
    return s["id"]


def use_set(folder, key, id, number=None):
    """The rules of a set take the place of the rules of this video, and hold from this version on. No id: the video keeps
    its rules, and changes to them stay with this video."""
    if not id:
        with _change(folder, key) as d:
            d["set"] = None
        return
    s = next((s for s in _sets() if s["id"] == id), None)
    if not s:
        raise AppError("That set of rules isn't there any more.")
    v = history.version(folder, key, number or history.versions(folder, key)[-1]["number"])
    wide = _wide(_kept(folder, v)) if any(r["kind"] == "logo" for r in s["rules"]) else 0
    # A logo that was learned in a wide video has another place and size in a tall one.
    fits = [r for r in s["rules"] if r["kind"] != "logo" or abs(r.get("shape", 0) / wide - 1) < 0.02]
    with _change(folder, key) as d:
        d["rules"], d["set"] = [{**r, "version": v["number"]} for r in fits], id


def rename_set(id, name):
    with _change_sets() as now:
        for s in now:
            if s["id"] == id:
                s["name"] = _name(name, now, id)


def remove_set(id):
    """Videos that use it keep their rules."""
    with _change_sets() as now:
        now[:] = [s for s in now if s["id"] != id]


# ---------- looking at the video

def _kept(folder, v):
    p = history.object_path(folder, v["sha256"])
    if not os.path.isfile(p):
        raise AppError(f"The saved copy of V{v['number']} is missing.")
    return p


def _end(path):
    """Where the picture ends; the sound is often a little longer."""
    try:
        out = subprocess.run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file", "-select_streams", "V:0", "-show_entries", "stream=duration",
                              "-of", "csv=p=0", path], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, **checking.LOW).stdout
        return float(out.split()[0].strip(b","))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    if d := probe(path).get("duration"):
        return d
    raise AppError("This video can't be read.")


def _box(box):
    try:
        x, y, w, h = (min(1.0, max(0.0, float(n))) for n in box)
    except (TypeError, ValueError):
        raise AppError("Draw a box around your logo first.")
    w, h = min(w, 1 - x), min(h, 1 - y)
    if w < 0.01 or h < 0.01:
        raise AppError("That box is too small. Draw it closely around your whole logo.")
    if w * h > 0.3:
        raise AppError("That box is too big. Draw it closely around your logo, without the picture beside it.")
    return [round(n, 4) for n in (x, y, w, h)]


def _looks(path, box, size, since=0, lasting=None):
    """The place of the logo in gray, a few times a second. Both the learning and the checking cut it out like this."""
    x, y, w, h = box
    dx, dy = w * PAD / size[0], h * PAD / size[1]
    left, top = max(0, x - dx), max(0, y - dy)
    wide, high = min(1, x + w + dx) - left, min(1, y + h + dy) - top
    row, rows = size[0] + 2 * PAD, size[1] + 2 * PAD
    see = f"fps={RATE}:round=up,crop=iw*{wide:.5f}:ih*{high:.5f}:iw*{left:.5f}:ih*{top:.5f}:exact=1,scale={row}:{rows}:flags=area,format=gray"
    run = subprocess.Popen([tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file", *(["-ss", f"{since:.3f}"] if since else []), "-i", os.path.abspath(path),
                            *(["-t", f"{lasting:.3f}"] if lasting else []), "-map", "0:V:0", "-vf", see, "-f", "rawvideo", "-"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **checking.LOW)
    try:
        while len(data := run.stdout.read(row * rows)) == row * rows:
            yield data
    finally:
        run.kill()
        run.stdout.close()
        run.wait()


def _wide(path):
    """How wide the picture is for its height."""
    info = probe(path)
    return round((info.get("width") or 16) / (info.get("height") or 9), 4)


def _shape(path, box):
    """Spots across and down for this box, as wide as it looks in the video."""
    info = probe(path)
    w, h = box[2] * (info.get("width") or 16), box[3] * (info.get("height") or 9)
    return (GRID, max(8, round(GRID * h / w))) if w >= h else (max(8, round(GRID * w / h)), GRID)


class _Logo:
    """The edges of a logo: places in the gray picture, and how the brightness goes up or down there."""
    def __init__(self, size, places, want):
        row = size[0] + 2 * PAD
        self.want, self.power = want, math.sqrt(sum(map(operator.mul, want, want)))
        # Two values for each place: right minus left, and below minus above.
        up = operator.itemgetter(*(p for q in places for p in (q + 1, q + row)))
        down = operator.itemgetter(*(p for q in places for p in (q - 1, q - row)))
        self.edges = lambda picture: list(map(operator.sub, up(picture), down(picture)))
        self.size, self.row, self.last = size, row, 0
        self.moves = sorted((y * row + x for y in range(-REACH, REACH + 1) for x in range(-REACH, REACH + 1)), key=abs)

    def _agrees(self, picture, by):
        if by:
            picture = picture[by:] + bytes(by) if by > 0 else bytes(-by) + picture[:by]
        x = self.edges(picture)
        power = math.sqrt(sum(map(operator.mul, x, x)))
        return sum(map(operator.mul, x, self.want)) / (power * self.power) if power else 0.0

    def seen(self, picture):
        """From 0 (not there) to 1."""
        best = self._agrees(picture, self.last)
        if best >= SURE:
            return best
        for by in self.moves:
            if (now := self._agrees(picture, by)) > best:
                best, self.last = now, by
                if best >= SURE:
                    break
        return best


def _edges(picture, size):
    row = size[0] + 2 * PAD
    inside = [y * row + x for y in range(PAD, PAD + size[1]) for x in range(PAD, PAD + size[0])]
    return inside, [(picture[p + 1] - picture[p - 1], picture[p + row] - picture[p - row]) for p in inside]


def _pick(places, found):
    """The strongest edges, as [place, across, down]."""
    strong = sorted((abs(x) + abs(y), p, x, y) for p, (x, y) in zip(places, found) if abs(x) + abs(y) > STRONG)[-ENOUGH:]
    if len(strong) < LEAST:
        raise AppError("There is too little to recognize in that box. Stop where your logo is easy to see, and draw the box closely around it.")
    return sorted(s[1:] for s in strong)


def _logo(size, spots):
    return _Logo(size, [s[0] for s in spots], [n for s in spots for n in s[1:]])


def _learn(path, box, at):
    size, since = _shape(path, box), max(0.0, at - AROUND)
    pictures = list(_looks(path, box, size, since, 2 * AROUND))
    if not pictures:
        raise AppError("This video can't be read.")
    # The moment that was chosen shows what to look for; a few of the moments when it is there tell it from the picture behind it.
    first = pictures[min(len(pictures) - 1, round((at - since) * RATE))]
    places, found = _edges(first, size)
    rough = _logo(size, _pick(places, found))
    there = [p for p in pictures if rough.seen(p) >= 0.35] or [first]
    there = [there[i * len(there) // min(41, len(there))] for i in range(min(41, len(there)))]
    many = [_edges(p, size)[1] for p in there]
    steady = []
    for near in zip(*many):
        x, y = (sorted(n)[len(n) // 2] for n in zip(*near))
        off = sum(abs(a - x) + abs(b - y) for a, b in near) / len(near)
        steady.append((x, y) if off < 0.5 * (abs(x) + abs(y)) + 1 else (0, 0))
    spots = _pick(places, steady)
    return {"size": size, "spots": base64.b64encode(struct.pack(f"<{len(spots) * 3}h", *(n for s in spots for n in s))).decode()}


def _learned(r):
    data = base64.b64decode(r["learned"]["spots"])
    n = struct.unpack(f"<{len(data) // 2}h", data)
    return _logo(r["learned"]["size"], list(zip(n[::3], n[1::3], n[2::3])))


def _when_seen(r, path):
    logo = _learned(r)
    return [logo.seen(p) >= THERE for p in _looks(path, r["box"], r["learned"]["size"])]


def _check_logo(folder, key, r, path, number):
    seen = None
    if "skip" not in r:      # the version it was learned from shows where the logo begins and ends
        seen = _when_seen(r, _kept(folder, history.version(folder, key, r["version"])))
        a, b = (next((i for i, x in enumerate(s) if x), 0) / RATE for s in (seen, seen[::-1]))
        skip = [math.ceil(x) if x >= 0.5 else 0 for x in (a, b)]
        r["skip"] = skip if sum(skip) < len(seen) / RATE else [0, 0]

        def run(d, mine):
            mine["skip"] = r["skip"]
        _change_one(folder, key, r["id"], run)
    if seen is None or number != r["version"]:
        seen = _when_seen(r, path)
    if not seen:
        raise AppError("This video can't be read.")
    a, b = (x * RATE for x in r["skip"])
    gone = checking._runs([not x and a <= i < len(seen) - b for i, x in enumerate(seen)], 2, 2)
    return [{"start": x / RATE, "end": y / RATE} for x, y in gone]


def _check_ending(folder, key, r, path, number):
    model = _kept(folder, history.version(folder, key, r["version"]))
    if model == path:
        return []
    end, s = _end(path), r["seconds"]
    if end < s - 0.25:
        return [{"start": 0, "end": end, "kind": "picture"}]
    found = checking.compare(model, path, [], [max(0.0, _end(model) - s), max(0.0, end - s), s])["extra"]
    return [{"start": end - s + x["start"], "end": min(end, end - s + x["end"]), "kind": x["kind"]} for x in found]


def _check_length(folder, key, r, path, number):
    d = probe(path).get("duration")
    if not d:
        raise AppError("This video can't be read.")
    return [{"start": r["seconds"], "end": d}] if d > r["seconds"] + 0.1 else []


CHECKS = {"logo": _check_logo, "ending": _check_ending, "length": _check_length}


def _result_path(folder, key, number):
    return checking._path(folder, key, number)[:-5] + "-rules.json"


def _sign(r):
    return [r["id"], r["version"]]


def _asked(folder, key, number):
    """The version, and the rules it is held to."""
    v = history.version(folder, key, number)
    return v, [r for r in rules(folder, key) if r["kind"] in CHECKS and v["number"] >= r["version"]]


def saved(folder, key, number):
    """What was found before: {rule id: {state: kept|broken|failed, places, why}}. Rules without an answer are left out."""
    v, asked = _asked(folder, key, number)
    try:
        d = read_json(_result_path(folder, key, number))
        if (d["format"], d["sha256"]) == (FORMAT, v["sha256"]):
            return {r["id"]: d["found"][r["id"]] for r in asked if d["found"].get(r["id"], {}).get("for") == _sign(r)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return {}


def check(folder, key, number):
    """Hold a version to the rules. Answers are kept, because versions never change."""
    found = saved(folder, key, number)
    v, asked = _asked(folder, key, number)
    todo = [r for r in asked if r["id"] not in found]
    if todo:
        if not ready():
            raise AppError("Checking your rules needs FFmpeg, which isn't on this computer.")
        path = _kept(folder, v)
        for r in todo:
            try:
                places = CHECKS[r["kind"]](folder, key, r, path, v["number"])
                found[r["id"]] = {"state": "broken" if places else "kept", "places": places, "for": _sign(r)}
            except AppError as e:
                found[r["id"]] = {"state": "failed", "places": [], "why": str(e), "for": _sign(r)}
        # One that failed is tried again the next time Cutwillow opens.
        write_json(_result_path(folder, key, number), {"format": FORMAT, "sha256": v["sha256"], "found": {k: x for k, x in found.items() if x["state"] != "failed"}})
    return found


def says(r, x):
    """What was found for one rule, as (title, second line)."""
    at = [f"{clock(p['start'])} to {clock(p['end'])}" for p in x["places"]]
    where = ", ".join(at[:3]) + (f" and {len(at) - 3} more places" if len(at) > 3 else "")
    if x["state"] == "failed":
        return f"Couldn't check: {words(r)[0]}", x["why"]
    if r["kind"] == "logo":
        return ("Your logo wasn't seen", f"From {where}") if at else ("Your logo is there", "")
    if r["kind"] == "ending":
        kinds = " and ".join(k for k in ("picture", "sound") if any(p.get("kind") == k for p in x["places"]))
        return (f"The {kinds} of your ending changed", f"Compared with V{r['version']}, from {where}") if at else ("No change seen in your ending", f"Compared with V{r['version']}")
    return (f"Longer than {_long(r['seconds'])}", f"It lasts {clock(x['places'][0]['end'])}") if at else (f"Not longer than {_long(r['seconds'])}", "")


def told(folder, key, number, found=None):
    """Each rule with its answer, for the window and the assistant."""
    found = saved(folder, key, number) if found is None else found
    ok = _load(folder, key)["fine"].get(str(int(number)), [])
    return [{"id": r["id"], "kind": r["kind"], "version": r["version"], "state": found[r["id"]]["state"], "places": found[r["id"]]["places"], "fine": r["id"] in ok,
             **dict(zip(("title", "small"), says(r, found[r["id"]])))} for r in _asked(folder, key, number)[1] if r["id"] in found]


def broken(folder, key, number):
    """What the next version must put right, one line each."""
    return [f"{x['title']}" + (f" ({x['small'][0].lower()}{x['small'][1:]})" if x["small"] else "") for x in told(folder, key, number) if x["state"] == "broken" and not x["fine"]]


class Queue:
    """Checks that the window asked for. turn: shared with the other checks, so that only one thing at a time is heavy."""
    def __init__(self, turn=None):
        self.lock, self.turn, self.now, self.failed = threading.Lock(), turn or threading.Lock(), set(), {}

    def ask(self, folder, key, number):
        """-> {state: done|working|failed, rules: [...]}"""
        v, asked = _asked(folder, key, number)
        found = saved(folder, key, number)
        me = (os.path.normcase(folder), key, v["number"], str([_sign(r) for r in asked]))
        with self.lock:
            found = {**self.failed.get(me, {}), **found}
            if all(r["id"] in found for r in asked):
                return {"state": "done", "rules": told(folder, key, number, found)}
            if "" in found:
                return {"state": "failed", "why": found[""], "rules": []}
            if me not in self.now:
                self.now.add(me)
                threading.Thread(target=self._run, args=(me, folder, key, number), daemon=True).start()
        return {"state": "working", "rules": []}

    def _run(self, me, folder, key, number):
        try:
            with self.turn:
                bad = {k: x for k, x in check(folder, key, number).items() if x["state"] == "failed"}
        except AppError as e:
            bad = {"": str(e)}
        except Exception:      # an answer is always given: the window must not wait forever
            bad = {"": "Your rules couldn't be checked."}
        with self.lock:
            self.now.discard(me)
            if bad:
                self.failed[me] = bad
