"""Captions: writes down what is said in a video, and puts the words on the picture after the person checked them.
whisper.cpp and FFmpeg do the work on this computer.

Whisper alone skips sentences and is often seconds early. So the sound is first divided at the pauses that Find silences
finds, and every line starts where the talking starts. The result is kept as the next version; the video before it stays."""
import array, collections, contextlib, hashlib, json, os, re, shutil, subprocess, tempfile, threading, urllib.request, uuid, wave
from . import history, silence, talk
from .check import LOW
from .files import AppError, data_dir, is_video, probe, tool
from .silence import Job, Stopped

RATE = talk.RATE
LANGUAGES = {"en": "English", "es": "Spanish", "pt": "Portuguese", "de": "German", "id": "Indonesian", "tr": "Turkish", "fr": "French", "ar": "Arabic", "ur": "Urdu"}      # the ones that were tested
PIECE = 26.0          # seconds; Whisper listens to 30 at a time
UNSURE = 0.5
WIDE, TALL = 42, 26   # letters in one caption: a wide and a tall video
LONGEST, SHORTEST = 6.0, 1.0      # seconds that one caption stays
SIZES = {"small": 0.058, "medium": 0.076, "large": 0.096}      # height of a line, of the shorter side of the picture. app.js has the same ones
# A larger model that gets more words right, except in the languages where the one in the app already does well. Only fetched when the person asks.
BETTER_FOR = [x for x in LANGUAGES if x not in ("en", "es")]
BETTER = ("https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q5_1.bin",
          190085487, "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb")
ENDS = ".?!…؟۔।。？！"


def ready():
    return talk.ready() and silence.ready()


def better_path():
    return os.path.join(data_dir(), "speech", "better.bin")


def has_better():
    """Its contents were checked when it arrived."""
    with contextlib.suppress(OSError):
        return os.path.getsize(better_path()) == BETTER[1]
    return False


class Better:
    """The one download, asked for by the person. stage: None, downloading or failed."""
    def __init__(self):
        self.lock, self.stage, self.got, self.why, self.turn = threading.Lock(), None, 0, None, 0

    def look(self):
        return {"have": has_better(), "stage": self.stage, "got": self.got, "size": BETTER[1], "why": self.why}

    def start(self):
        with self.lock:
            if self.stage != "downloading" and not has_better():
                self.turn += 1
                self.stage, self.got, self.why = "downloading", 0, None
                threading.Thread(target=self._work, args=(self.turn,), daemon=True).start()
        return self.look()

    def stop(self):
        with self.lock:
            self.turn += 1
            self.stage = None
        return self.look()

    def _work(self, turn):
        part, stage, why = f"{better_path()}.{uuid.uuid4().hex[:8]}.part", None, None
        try:
            self._fetch(part, turn)
        except AppError as e:
            stage, why = "failed", str(e)
        except (OSError, ValueError):
            stage, why = "failed", "The download didn't work. Check your internet connection and try again."
        with contextlib.suppress(OSError):
            os.remove(part)
        with self.lock:
            if turn == self.turn:
                self.stage, self.why = stage, why

    def _fetch(self, part, turn):
        address, size, sha = BETTER
        os.makedirs(os.path.dirname(part), exist_ok=True)
        if shutil.disk_usage(os.path.dirname(part)).free < size * 1.2:
            raise AppError("There isn't enough free space on this disk for the download.")
        h = hashlib.sha256()
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Cutwillow"}), timeout=30) as r, open(part, "wb") as f:
            got = 0
            while chunk := r.read(1 << 18):
                got += len(chunk)
                if turn != self.turn or got > size:
                    break
                f.write(chunk)
                h.update(chunk)
                self.got = got
        if turn != self.turn:
            return
        if got != size or h.hexdigest() != sha:
            raise AppError("The download wasn't complete, or wasn't the file Cutwillow was tested with, so it wasn't kept.")
        os.replace(part, better_path())


# ---------- listening ----------
def _talking(path):
    """-> [[start, end]] where there is sound, without the pauses"""
    r = silence.find(path)
    if r.get("why"):
        raise AppError("This video has no sound, so there are no words to write down." if "no sound" in r["why"] else r["why"])
    out, at = [], 0.0
    for a, b in [*r["pauses"], (r["duration"], r["duration"])]:
        if a - at > 0.1:
            out.append([at, a])
        at = b
    return out


def _divide(spans, x):
    """Someone who talks for long without a pause is divided at the quietest moment."""
    out = []
    for a, b in spans:
        while b - a > PIECE:
            low, step = None, RATE // 50
            for i in range(int((a + PIECE * 0.6) * RATE), min(len(x), int((a + PIECE) * RATE)) - step, step):
                loud = sum(map(abs, x[i:i + step]))
                if low is None or loud < low[0]:
                    low = (loud, (i + step // 2) / RATE)
            cut = low[1] if low else a + PIECE
            out.append([a, cut])
            a = cut
        out.append([a, b])
    return out


def _group(spans):
    """Stretches of talking that fit in one piece. A long pause always starts a new one."""
    out = []
    for s in spans:
        if out and s[1] - out[-1][0][0] <= PIECE and s[0] - out[-1][-1][1] < 3:
            out[-1].append(s)
        else:
            out.append([s])
    return out


def _near(path):
    """Seen from the speech folder: whisper.cpp can't open a path with every letter of every language in it, such as a person's name."""
    try:
        return os.path.relpath(path, talk.HERE)
    except ValueError:      # another disk
        return path


def _whisper(names, language, job, step, better=False):
    """Write down these sound files; each gets a .json file beside it."""
    model, preset = (better_path(), "small") if better else (talk.MODEL, "base")
    threads = str(min(8, max(2, (os.cpu_count() or 4) // 2)))
    # -dtw is how the time of each word is found; it doesn't work together with flash attention (-nfa turns that off)
    run = subprocess.Popen([talk.TOOL, "-m", _near(model), "-l", language, "-ojf", "-np", "-t", threads, "-dtw", preset, "-nfa", *[y for n in names for y in ("-f", _near(n))]],
                           cwd=talk.HERE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **LOW)
    try:
        while run.poll() is None:
            if job.stop:
                raise Stopped
            step(sum(os.path.exists(n + ".json") for n in names))
            with contextlib.suppress(subprocess.TimeoutExpired):
                run.wait(0.3)
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
    if run.returncode:
        raise AppError("The words couldn't be written down. Try again.")


def _read(name):
    """-> (language, [[text, start, how sure from 0 to 1, end]])
    The time that comes with a token is where it ends. So a word starts where the one before it ends, or later after a short pause."""
    with open(name, "rb") as f:
        d = json.loads(f.read().decode("latin-1"), strict=False)      # one letter can be divided over two tokens, so the bytes are joined first
    out, before = [], 0.0
    for s in d["transcription"]:
        fresh = True
        for k in s["tokens"]:
            t = k["text"]
            if t.startswith("[_"):
                continue
            if fresh or t.startswith(" ") or not out:
                out.append([t, before, 1.0, k["t_dtw"] / 100])
            else:
                out[-1][0] += t
            fresh = False
            if re.search(r"[^\W_]|[\x80-\xff]", t):      # not for a comma
                out[-1][2] = min(out[-1][2], k["p"])
                out[-1][3] = before = k["t_dtw"] / 100
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|\xe2\x99\xaa", lambda m: "\0" * len(m[0]), "".join(w[0] for w in out))      # [Applause], (door closes)
    at = 0
    for w in out:
        w[0], at = text[at:at + len(w[0])].replace("\0", "").encode("latin-1").decode("utf-8", "ignore").strip(), at + len(w[0])
    out = [w for w in out if re.search(r"\w", w[0])]
    for w in out:
        w[1] = max(w[1], w[3] - 0.12 - 0.05 * len(w[0]), 0.0)      # longer than people take for a word this long: there was a pause before it
    if len(out) >= 8 and len({w[0].lower() for w in out}) <= len(out) // 6:      # the same word again and again: nobody said that
        out = []
    return d["result"]["language"], out


def _place(words, group):
    """Give each word its stretch of talking. The first word there starts with the sound, and the last one ends with it. -> [[text, start, end, sure, stretch]]"""
    def far(g, t):
        return 0 if g[0] <= t <= g[1] + 0.25 else min(abs(t - g[0]), abs(t - g[1]))
    out, last = [], 0
    for text, t, sure, end in words:
        last = max(last, min(range(len(group)), key=lambda i: far(group[i], end)))      # words come in order
        out.append([text, max(t, out[-1][1] if out else 0), 0, sure, last])
    for i, w in enumerate(out):
        a, b = group[w[4]]
        if i == 0 or out[i - 1][4] != w[4]:
            w[1] = a
        w[1] = min(max(w[1], a), b)
        w[2] = b if i + 1 == len(out) or out[i + 1][4] != w[4] else min(max(out[i + 1][1], w[1]), b)
    return out


def _size_of(ws):
    return sum(len(w[0]) + 1 for w in ws) - 1


def _share(ws, most):
    """A sentence that is too long for one caption, divided into about equal parts, at a comma where there is one. Never one word alone if it can be helped."""
    if _size_of(ws) <= most and ws[-1][2] - ws[0][1] <= LONGEST:
        return [ws]
    ideal, best = _size_of(ws) / -(-_size_of(ws) // most), [(0, None)]
    for j in range(1, len(ws) + 1):
        ways = []
        for i in range(j - 1, -1, -1):
            n = _size_of(ws[i:j])
            if i < j - 1 and (n > most or ws[j - 1][2] - ws[i][1] > LONGEST):
                break
            bad = ((n - ideal) / most) ** 2 + (0.3 if i == j - 1 else 0) + (0 if j == len(ws) or ws[j - 1][0][-1] in ",،;:" else 0.08)
            ways.append((best[i][0] + bad, i))
        best.append(min(ways))
    out, j = [], len(ws)
    while j:
        i = best[j][1]
        out.insert(0, ws[i:j])
        j = i
    return out


def _lines(words, most):
    """Words -> captions of one short sentence or a part of it. words: [[text, start, end, sure]] in order"""
    parts = []
    for w in words:
        if parts and w[1] - parts[-1][-1][2] < 0.4 and not (parts[-1][-1][0][-1] in ENDS and _size_of(parts[-1]) > 8):
            parts[-1].append(w)
        else:
            parts.append([w])
    out = [x for ws in parts for x in _share(ws, most)]
    made = []
    for i, ws in enumerate(out):
        after = out[i + 1][0][1] if i + 1 < len(out) else ws[-1][2] + SHORTEST
        end = max(ws[-1][2], min(after, max(ws[0][1] + SHORTEST, ws[-1][2] + 0.2)))
        made.append({"start": round(ws[0][1], 2), "end": round(end, 2), "text": " ".join(w[0] for w in ws),
                     "unsure": [j for j, w in enumerate(x for w in ws for x in [w] * len(w[0].split())) if w[3] < UNSURE]})
    return [x for x in made if x["end"] - x["start"] >= 0.1]


def write_down(path, language="auto", job=None):
    """-> {language, lines: [{start, end, text, unsure: [numbers of words]}]}, or with "why" when there is nothing to show"""
    job, path = job or Job(), os.path.abspath(path)
    if language != "auto" and language not in LANGUAGES:
        raise AppError("Cutwillow can't write captions in that language yet.")
    if not ready():
        raise AppError("The speech tool isn't here. Install Cutwillow again to get it.")
    wide = _shape(path)
    spans = _talking(path)
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", path, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(RATE),
                            "-af", "aresample=async=1:first_pts=0", "-f", "s16le", os.path.join(tmp, "all")], stdin=subprocess.DEVNULL, capture_output=True, **LOW)
        if r.returncode:
            raise AppError("The sound of this video can't be read.")
        x = array.array("h")
        with open(os.path.join(tmp, "all"), "rb") as f:
            x.frombytes(f.read())
        groups = _group(_divide(spans, x))
        if not groups:
            return {"language": None, "lines": [], "why": "Nobody seems to talk in this video."}

        def sound(name, a, b):
            a, b = max(0, int((a - 0.2) * RATE)), int((b + 0.2) * RATE)
            name = os.path.join(tmp, name)
            with wave.open(name, "wb") as w:
                w.setparams((1, 2, RATE, 0, "NONE", ""))
                w.writeframes(x[a:b].tobytes())
            return name, a / RATE
        pieces = [sound(f"{i}.wav", g[0][0], g[-1][1]) for i, g in enumerate(groups)]
        if language == "auto":      # one language for the whole video, from the longest of the first pieces
            first = max(range(min(6, len(groups))), key=lambda i: groups[i][-1][1] - groups[i][0][0])
            _whisper([pieces[first][0]], "auto", job, lambda n: None)
            language = _read(pieces[first][0] + ".json")[0]
            os.remove(pieces[first][0] + ".json")
            if language not in LANGUAGES:
                return {"language": None, "lines": [], "why": "Cutwillow isn't sure which language this is. Choose it above."}
        better = language in BETTER_FOR and has_better()
        def step(n):
            job.part = min(0.97, n / len(pieces))
        _whisper([n for n, _ in pieces], language, job, step, better)
        words, missed = [], []
        for g, (name, at) in zip(groups, pieces):
            said = _place([[t, s + at, p, e + at] for t, s, p, e in _read(name + ".json")[1]], g)
            words += said
            if len(g) > 1:      # now and then a sentence is skipped
                missed += [s for i, s in enumerate(g) if s[1] - s[0] >= 0.8 and not any(w[4] == i for w in said)]
        if missed:
            again = [sound(f"again{i}.wav", *s) for i, s in enumerate(missed)]
            _whisper([n for n, _ in again], language, job, lambda n: None, better)
            for s, (name, at) in zip(missed, again):
                words += _place([[t, a + at, p, e + at] for t, a, p, e in _read(name + ".json")[1]], [s])
    words.sort(key=lambda w: w[1])
    lines = _lines([w[:4] for w in words], WIDE if wide else TALL)
    return {"language": language, "lines": lines, **({} if lines else {"why": "No words were heard in this video."})}


# ---------- on the picture ----------
def _size(path):
    """Width and height as people see it: a phone often stores a tall video on its side."""
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file", "-select_streams", "V:0", "-show_entries", "stream=width,height:stream_side_data=rotation", "-of", "json", path],
                       stdin=subprocess.DEVNULL, capture_output=True, **LOW)
    try:
        s = json.loads(r.stdout)["streams"][0]
        turn = next((d["rotation"] for d in s.get("side_data_list", []) if "rotation" in d), 0)
        return (s["height"], s["width"]) if round(float(turn)) % 180 else (s["width"], s["height"])
    except (ValueError, KeyError, IndexError):
        raise AppError("This video can't be read. MP4 files work best.")


def _shape(path):
    w, h = _size(path)
    return w > h


def check_lines(lines, length):
    """What came back from the window: in order, inside the video, and not empty."""
    out = []
    for x in lines:
        a, b, text = float(x["start"]), float(x["end"]), " ".join(str(x["text"]).split())
        if text and 0 <= a < b and a < length:
            out.append({"start": round(a, 2), "end": round(min(b, length), 2), "text": text[:300]})
    out.sort(key=lambda x: x["start"])
    for x, y in zip(out, out[1:]):
        x["end"] = min(x["end"], y["start"])
    out = [x for x in out if x["end"] > x["start"]]
    if not out:
        raise AppError("There are no words to put on the video.")
    return out


def _ass(lines, width, height, size, place="bottom"):
    def t(s):
        c = round(s * 100)
        return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"
    short = min(width, height)
    big, low = round(short * SIZES[size]), round(height * (0.07 if width > height else 0.16))      # nearer to the edge of a tall video, the buttons of phone apps cover it
    where = 8 if place == "top" else 2
    say = lambda s: s.replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")      # a mark that isn't seen, so that \\N in someone's words stays as it is
    return ("[Script Info]\nScriptType: v4.00+\n" f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: C,Segoe UI,{big},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{big * 0.07:.1f},{big * 0.03:.1f},{where},{width // 16},{width // 16},{low},-1\n\n"      # the last -1: Arabic starts on the right by itself
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            + "".join(f"Dialogue: 0,{t(x['start'])},{t(x['end'])},C,,0,0,0,,{say(x['text'])}\n" for x in lines))


def srt(lines):
    """The same captions as a file for YouTube and other programs."""
    def t(s):
        m = round(s * 1000)
        return f"{m // 3600000:02d}:{m // 60000 % 60:02d}:{m // 1000 % 60:02d},{m % 1000:03d}"
    return "".join(f"{i}\n{t(x['start'])} --> {t(x['end'])}\n{x['text']}\n\n" for i, x in enumerate(lines, 1))


def save_file(path, lines):
    """Write the subtitle file beside the video, with a name that isn't taken. -> its path"""
    lines = check_lines(lines, probe(path).get("duration") or float("inf"))
    base, n = os.path.splitext(os.path.abspath(path))[0], 1
    while True:
        to = f"{base}{f' {n}' if n > 1 else ''}.srt"
        try:
            with open(to, "x", encoding="utf-8", newline="\r\n") as f:
                f.write(srt(lines))
            return to
        except FileExistsError:
            n += 1


def add(path, lines, size="medium", language=None, job=None, into=None, place="bottom"):
    """Put the captions on the newest version and keep the result as the next one. A video that isn't a version yet is kept
    as one first. -> path of the new video"""
    job, path = job or Job(), os.path.abspath(path)
    folder, h, info = os.path.dirname(path), history.lookup(path), probe(path)
    if h and h["current"] and h["current"] != h["versions"][-1]["number"]:
        raise AppError(f"V{h['current']} isn't the newest version. Bring it back first.")
    on, source = history.captioned(path), path
    if on and not on["exact"]:
        raise AppError(f"This video already has the captions from V{on['number']}, so new ones would cover them. Bring back V{on['number']} to change them.")
    if on:      # corrected words go on the picture as it was before the first ones
        source = history.object_path(folder, history.version(folder, h["key"], on["under"])["sha256"])
        if not os.path.isfile(source):
            raise AppError("The saved copy of the version without captions is missing.")
    if size not in SIZES or not info.get("duration"):
        raise AppError("This video can't be read. MP4 files work best.")
    lines = check_lines(lines, info["duration"])
    history._room(folder, (2 if h and h["current"] else 3) * os.path.getsize(path), "the video with captions")
    h = history.keep_first(path, into)
    tmp = os.path.join(history._root(folder), f"captions-{uuid.uuid4().hex[:12]}.mp4")
    made, same = None, False
    try:
        with tempfile.TemporaryDirectory() as box:
            width, height = (n // 2 * 2 for n in _size(source))
            with open(os.path.join(box, "c.ass"), "w", encoding="utf-8") as f:
                f.write(_ass(lines, width, height, size, place))
            sound = ["-map", "0:a:0", "-c:a", *(["copy"] if silence.has_sound(source, "codec_name") == b"aac" else ["aac", "-b:a", "192k"])] if silence.has_sound(source) else []
            silence.write(source, "[0:V:0]scale='trunc(iw/2)*2:trunc(ih/2)*2',format=yuv420p,ass=c.ass[v]", sound, info["duration"], tmp, job, "The video with captions", cwd=box)
        if job.stop:
            raise Stopped
        with contextlib.suppress(OSError):
            same = (history.lookup(path) or {}).get("current") == h["current"] == history.versions(folder, h["key"])[-1]["number"]
        if not same:
            raise AppError("This video changed or got a newer version while the captions were being added. Nothing was saved. Try again on the newest one.")
        made = silence.new_name(folder, h["versions"], "captions")
        os.rename(tmp, made)
        home = history.project_folder(folder, h["key"])
        done = "Captions corrected" if on else "Captions added"
        edits = [{"text": done, "label": done, "start": lines[0]["start"], "end": lines[-1]["end"]}]
        history.save(made, video=h["key"], prompts=["Correct the captions" if on else "Add captions"], summary=done, made_by="Cutwillow, on this computer", changes=[done], project=None if home and os.path.isdir(home) else False,
                     extra={"tool": "captions", "captions": {"under": on["under"] if on else h["current"], "language": language if language in LANGUAGES else None, "size": size, "place": "top" if place == "top" else "bottom", "lines": lines}, "edits": edits})
        return made
    except BaseException:
        if made:      # written by us a moment ago, and not kept as a version
            with contextlib.suppress(OSError):
                os.remove(made)
        raise
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)


class Desk:
    """What the window asked for, done in the background: writing down the words, and putting them on a video. One of each for each video."""
    def __init__(self):
        self.lock, self.turn, self.heard, self.jobs = threading.Lock(), threading.Lock(), collections.OrderedDict(), {}

    @property
    def busy(self):
        return any(j.state == "working" for j in list(self.jobs.values()))

    def _me(self, path, language):
        st = os.stat(path)
        return os.path.normcase(path), st.st_size, st.st_mtime_ns, language, language not in ("en", "es") and has_better()      # asked again with the better words, it starts again

    def listen(self, path, language="auto"):
        """Start, or say how far it is. -> {state: working, part}, {state: done, language, lines} or {state: failed, why}"""
        me = self._me(path, language)
        with self.lock:
            job = self.heard.get(me)
            if job is None or job.state == "stopped":
                job = self.heard[me] = Job()
                job.found = {}
                while len(self.heard) > 8 and (old := next((k for k, j in self.heard.items() if j.state != "working"), None)):
                    del self.heard[old]
                threading.Thread(target=self._listen, args=(job, path, language), daemon=True).start()
            if job.state == "failed":      # asked again, it is tried again
                del self.heard[me]
            return {"state": job.state, "part": round(job.part, 3), "why": job.why, **(job.found if job.state == "done" else {})}

    def _listen(self, job, path, language):
        try:
            with self.turn:      # one at a time: each uses half of the computer
                if job.stop:
                    raise Stopped
                job.found = write_down(path, language, job)
            job.why, job.state = job.found.get("why"), "done"
        except Stopped:
            job.state = "stopped"
        except AppError as e:
            job.why, job.state = str(e), "failed"
        except Exception:      # the window must not wait forever
            job.why, job.state = "Cutwillow couldn't write down the words in this video.", "failed"

    def quit(self, path, language="auto"):
        """The person closed it before it was done."""
        with self.lock:
            job = self.heard.get(self._me(path, language))
            if job and job.state == "working":
                job.stop = True

    def start(self, path, lines, size, language, into=None, place="bottom"):
        if not is_video(path):
            raise AppError("That video can't be found.")
        me = os.path.normcase(path)
        with self.lock:
            if me in self.jobs and self.jobs[me].state == "working":
                raise AppError("Captions are already being added to this video.")
            job = self.jobs[me] = Job()
        threading.Thread(target=self._add, args=(job, path, lines, size, language, into, place), daemon=True).start()
        return self.progress(path)

    def _add(self, job, path, lines, size, language, into, place):
        try:
            job.video = add(path, lines, size, language, job, into, place)
            job.state = "done"
        except Stopped:
            job.state = "stopped"
        except AppError as e:
            job.why, job.state = str(e), "failed"
        except Exception as e:
            job.why, job.state = f"The captions couldn't be added: {e}", "failed"

    progress, stop = silence.Desk.progress, silence.Desk.stop
