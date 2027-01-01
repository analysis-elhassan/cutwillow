"""Find silences: shows the long pauses in a video, and cuts the ones the person chose. FFmpeg does the work; no AI.

The video itself is never changed. The shorter one is a new file, kept as the next version, and that version remembers
which parts were cut, so that notes, Compare and the next request know about it."""
import array, collections, contextlib, math, operator, os, re, subprocess, tempfile, threading, uuid
from . import history
from .check import LOW
from .files import AppError, clock, is_video, probe, tool

HZ = 16000
STEP = HZ // 50       # the loudness is measured 50 times a second
FLOOR = -90.0         # decibels; nothing at all
NOTHING = -55.0       # a video whose loudest moments are below this has no real sound
RANGE = 37.0          # speech stays within this many decibels of the loudest moments
NOISE = 6.0           # how far the sound of an empty room goes up and down
SHORTEST = 0.5        # seconds; shorter pauses are part of talking
WAVE = 1200           # bars in the picture of the sound
LEAST_CUT = 0.1
LONG = 20000          # letters; a command in Windows has room for 32,000
ENCODERS = (("h264_mf", "-rate_control", "quality", "-quality", "80"),      # part of Windows
            ("libx264", "-crf", "18", "-preset", "veryfast"),               # not in the FFmpeg that comes with the app
            ("libopenh264", "-rc_mode", "quality", "-qmin", "10", "-qmax", "24"))


def ready():
    return bool(tool("ffmpeg") and tool("ffprobe"))


def _start(*args):
    return [tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", *args]


def _levels(path):
    """-> (decibels of each 50th of a second, its highest point from 0 to 1)"""
    db, top = [], []
    # The low rumble of traffic or a fan would hide a pause.
    run = subprocess.Popen(_start("-i", os.path.abspath(path), "-map", "0:a:0?", "-vn", "-ac", "1", "-ar", str(HZ), "-af", "aresample=async=1:first_pts=0,highpass=f=120", "-f", "s16le", "-"),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **LOW)
    with run.stdout:
        while len(data := run.stdout.read(STEP * 2)) == STEP * 2:
            x = array.array("h", data)
            db.append(max(FLOOR, 10 * math.log10(sum(map(operator.mul, x, x)) / STEP / 32768 ** 2 + 1e-12)))
            top.append(max(max(x), -min(x)) / 32768)
    run.wait()
    return db, top


def _limit(db):
    """Below this it counts as silence. Every recording is different: a quiet room, a fan, a soft voice."""
    s = sorted(db)
    low, high = s[len(s) // 20], s[len(s) * 49 // 50]
    return None if high < NOTHING else min(max(low + NOISE, high - RANGE), high - 12)


def find(path):
    """-> {duration, wave: [0 to 1], pauses: [[start, end]]}, or with "why" when there is nothing to find."""
    length = probe(path).get("duration")
    if not length:
        raise AppError("This video can't be read. MP4 files work best.")
    db, top = _levels(path)
    if not db:
        return {"duration": length, "wave": [], "pauses": [], "why": "This video has no sound, so there are no pauses to find."}
    missing = int(length * 50) - len(db)      # the sound can end before the picture
    db, top = db + [FLOOR] * missing, top + [0] * missing
    per, high = max(1, math.ceil(len(top) / WAVE)), max(top) or 1
    out = {"duration": length, "wave": [round(max(top[i:i + per]) / high, 3) for i in range(0, len(top), per)], "pauses": []}
    limit = _limit(db)
    if limit is None:
        return {**out, "why": "This video is silent from start to end."}
    since = None
    for i, x in enumerate([*db, 0]):
        if x < limit:
            since = i if since is None else since
        elif since is not None:
            if (i - since) / 50 >= SHORTEST:
                out["pauses"].append([since / 50, length if i == len(db) else i / 50])
            since = None
    return out


def _clean(cuts, length, fps):
    """The parts to cut, in order and on the edges between pictures, so that picture and sound stay together."""
    out = []
    for a, b in sorted((float(a), float(b)) for a, b in cuts):
        if not (math.isfinite(a) and math.isfinite(b)):
            raise AppError("Those pauses can't be read.")
        a, b = max(0.0, a), min(length, b)
        if fps:      # halfway between two pictures, where rounding can't move one to the other side
            a = 0.0 if a * fps < 0.5 else (round(a * fps) - 0.5) / fps
            b = (round(b * fps) - 0.5) / fps if b < length - 0.5 / fps else length
        if out and a <= out[-1][1]:
            out[-1][1] = max(b, out[-1][1])
        elif b - a >= LEAST_CUT:
            out.append([a, b])
    if not out:
        raise AppError("Choose at least one pause to cut.")
    if length - sum(b - a for a, b in out) < 0.5:
        raise AppError("Almost nothing of the video would be left.")
    return out


def _by_time(t, edges, values):
    """values[0] before the first edge, values[1] after it, and so on. Written as a tree: FFmpeg can't read a sum of more than about 100 parts."""
    if not edges:
        return values[0]
    m = len(edges) // 2
    return f"if(lt({t},{edges[m]:.5f}),{_by_time(t, edges[:m], values[:m + 1])},{_by_time(t, edges[m + 1:], values[m + 1:])})"


def _graph(cuts, sound):
    keep = _by_time("t", [x for c in cuts for x in c], ["1", "0"] * len(cuts) + ["1"])
    gone, ends = [0.0], [b for _, b in cuts]
    for a, b in cuts:
        gone.append(gone[-1] + b - a)
    see = f"[0:V:0]setpts=PTS-STARTPTS,select='{keep}',setpts='PTS-({_by_time('T', ends, [f'{x:.5f}' for x in gone])})/TB',scale='trunc(iw/2)*2:trunc(ih/2)*2',format=yuv420p[v]"
    # Pieces of 64 samples, about a thousandth of a second: with larger ones, many cuts would add up to a visible delay.
    hear = f";[0:a:0]aresample=async=1:first_pts=0,asetnsamples=n=64:p=0,aselect='{keep}',asetpts=N/SR/TB,asetnsamples=n=1024:p=0[a]"
    return see + (hear if sound else "")


def _encoder(path):
    """The first one that works on this computer with this video."""
    for name, *options in ENCODERS:
        r = subprocess.run(_start("-i", path, "-map", "0:V:0", "-frames:v", "3", "-vf", "scale='trunc(iw/2)*2:trunc(ih/2)*2',format=yuv420p", "-c:v", name, *options, "-f", "null", "-"),
                           stdin=subprocess.DEVNULL, capture_output=True, **LOW)
        if r.returncode == 0:
            return ["-c:v", name, *options]
    raise AppError("This video can't be written on this computer.")


def write(path, graph, sound, left, to, job, what="The shorter video", cwd=None):
    """Write a changed video with FFmpeg: graph makes the picture [v], sound says where the sound comes from, left is its length.
    job.part goes from 0 to 1; job.stop ends it."""
    with tempfile.TemporaryDirectory() as tmp, open(os.path.join(tmp, "said"), "w+b") as said:
        if len(graph) > LONG:
            with open(os.path.join(tmp, "graph"), "w") as f:
                f.write(graph)
            graph = ["-/filter_complex", os.path.join(tmp, "graph")]
        else:
            graph = ["-filter_complex", graph]
        run = subprocess.Popen(_start("-i", path, *graph, "-map", "[v]", *sound, *_encoder(path),
                                      "-fps_mode", "vfr", "-movflags", "+faststart", "-progress", "pipe:1", "-y", to),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=said, text=True, cwd=cwd, **LOW)
        try:
            with run.stdout:
                for line in run.stdout:
                    if job.stop:
                        raise Stopped
                    key, _, value = line.strip().partition("=")
                    if key == "out_time_us" and value.isdigit():
                        job.part = min(0.99, int(value) / 1e6 / left)
            if run.wait():
                said.seek(0)
                full = b"No space left" in said.read()
                raise AppError("There isn't enough free space on this disk. Nothing was changed." if full else f"{what} couldn't be written. Nothing was changed.")
        finally:
            if run.poll() is None:
                run.kill()
                run.wait()
    made = probe(to).get("duration") or 0
    if abs(made - left) > 0.5:
        raise AppError(f"{what} didn't come out right, so it wasn't kept. Nothing was changed.")


class Stopped(Exception):
    pass


class Job:
    def __init__(self):
        self.part, self.stop, self.state, self.why, self.video = 0.0, False, "working", None, None


def new_name(folder, past, what="no silences"):
    """A new file name that no file and no earlier version has."""
    base, taken = os.path.splitext(past[-1]["file"])[0], {v["file"].lower() for v in past}
    base, n = re.sub(rf" - {what}( \d+)?$", "", base), 1
    while True:
        name = f"{base} - {what}{f' {n}' if n > 1 else ''}.mp4"
        if name.lower() not in taken and not os.path.exists(os.path.join(folder, name)):
            return os.path.join(folder, name)
        n += 1


def cut(path, cuts, longer=None, job=None, into=None):
    """Cut these parts out of the newest version and keep the result as the next one. A video that isn't a version yet is
    kept as one first. -> path of the new video"""
    job, path = job or Job(), os.path.abspath(path)
    folder, h = os.path.dirname(path), history.lookup(path)
    if h and h["current"] and h["current"] != h["versions"][-1]["number"]:
        raise AppError(f"V{h['current']} isn't the newest version. Bring it back first.")
    info = probe(path)
    if not info.get("duration"):
        raise AppError("This video can't be read. MP4 files work best.")
    length = info["duration"]
    cuts = _clean(cuts, length, info.get("fps"))
    history._room(folder, (2 if h and h["current"] else 3) * os.path.getsize(path), "the shorter video")
    h = history.keep_first(path, into)
    tmp = os.path.join(history._root(folder), f"cutting-{uuid.uuid4().hex[:12]}.mp4")      # not in the folder itself, where a half-written video would be noticed
    made, same = None, False
    try:
        sound = bool(has_sound(path))
        write(path, _graph(cuts, sound), ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"] if sound else [], length - sum(b - a for a, b in cuts), tmp, job)
        if job.stop:
            raise Stopped
        with contextlib.suppress(OSError):
            same = (history.lookup(path) or {}).get("current") == h["current"] == history.versions(folder, h["key"])[-1]["number"]
        if not same:
            raise AppError("This video changed or got a newer version while the silences were being cut. Nothing was saved. Try again on the newest one.")
        made = new_name(folder, h["versions"])
        os.rename(tmp, made)
        edits, gone = [], 0.0
        for a, b in cuts:
            at, n = round(a - gone, 3), round(b - a, 3)
            label = f"Cut {n:.1f} second{'' if f'{n:.1f}' == '1.0' else 's'} of silence"
            edits.append({"text": f"{clock(at)} {label}", "label": label, "start": at, "end": at, "shift": -n})
            gone += b - a
        home = history.project_folder(folder, h["key"])
        say = {0.5: "half a second", 1: "1 second", 2: "2 seconds"}.get(longer)
        history.save(made, video=h["key"], prompts=["Cut the silences" + (f" longer than {say}" if say else "")], summary="Silences cut", made_by="Cutwillow, no AI used",
                     changes=[e["text"] for e in edits], project=None if home and os.path.isdir(home) else False,
                     extra={"tool": "silences", "cuts": [[round(a, 3), round(b, 3)] for a, b in cuts], "edits": edits})
        return made
    except BaseException:
        if made:      # written by us a moment ago, and not kept as a version
            with contextlib.suppress(OSError):
                os.remove(made)
        raise
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def has_sound(path, ask="index"):
    r = subprocess.run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file", "-select_streams", "a:0", "-show_entries", f"stream={ask}", "-of", "csv=p=0", path],
                       stdin=subprocess.DEVNULL, capture_output=True, **LOW)
    return r.stdout.strip()


class Desk:
    """What the window asked for, done in the background: listening to a video, and one cut for each video."""
    def __init__(self):
        self.lock, self.turn, self.heard, self.jobs = threading.Lock(), threading.Lock(), collections.OrderedDict(), {}

    @property
    def busy(self):
        return any(j.state == "working" for j in list(self.jobs.values()))

    def listen(self, path):
        """-> {state: working}, {state: done, duration, wave, pauses} or {state: failed, why}"""
        st = os.stat(path)
        me = (os.path.normcase(path), st.st_size, st.st_mtime_ns)
        with self.lock:
            if me not in self.heard:
                self.heard[me] = {"state": "working"}
                while len(self.heard) > 8:
                    self.heard.popitem(last=False)
                threading.Thread(target=self._listen, args=(me, path), daemon=True).start()
            r = self.heard[me]
            if r["state"] == "failed":      # asked again, it is tried again
                del self.heard[me]
            return r

    def _listen(self, me, path):
        try:
            with self.turn:
                r = {"state": "done", **find(path)}
        except AppError as e:
            r = {"state": "failed", "why": str(e)}
        except Exception:      # the window must not wait forever
            r = {"state": "failed", "why": "Cutwillow couldn't listen to this video."}
        with self.lock:
            self.heard[me] = r

    def start(self, path, cuts, longer, into=None):
        if not is_video(path):
            raise AppError("That video can't be found.")
        me = os.path.normcase(path)
        with self.lock:
            if me in self.jobs and self.jobs[me].state == "working":
                raise AppError("The silences in this video are already being cut.")
            job = self.jobs[me] = Job()
        threading.Thread(target=self._cut, args=(job, path, cuts, longer, into), daemon=True).start()
        return self.progress(path)

    def _cut(self, job, path, cuts, longer, into):
        try:
            job.video = cut(path, cuts, longer, job, into)
            job.state = "done"
        except Stopped:
            job.state = "stopped"
        except AppError as e:
            job.why, job.state = str(e), "failed"
        except Exception as e:
            job.why, job.state = f"The silences couldn't be cut: {e}", "failed"

    def progress(self, path):
        j = self.jobs.get(os.path.normcase(path))
        return {"state": j.state, "part": round(j.part, 3), "why": j.why, "video": j.video} if j else {"state": "none"}

    def stop(self, path):
        if j := self.jobs.get(os.path.normcase(path)):
            j.stop = True
        return self.progress(path)
