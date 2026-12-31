"""Small file helpers: safe writes, a lock between programs, and facts about a video."""
import contextlib, json, os, re, shutil, subprocess, sys, time

VIDEO = re.compile(r"\.(mp4|mov|m4v|webm|mkv|avi)$", re.I)
NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def data_dir():
    """The app's own settings on this computer: recent videos and the library. Never your videos."""
    d = os.environ.get("CUTWILLOW_DATA") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"), "Cutwillow")
    os.makedirs(d, exist_ok=True)
    return d


class AppError(Exception):
    """A problem to show to the person in plain words."""


def is_video(path):
    return bool(path) and bool(VIDEO.search(path)) and os.path.isfile(path)


def stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def write_atomic(path, data):
    """Write the whole file or nothing: a crash can't leave half a file behind."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{time.time_ns()}.tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(6):      # OneDrive or antivirus can hold a file for a moment
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.1 * (attempt + 1))
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(tmp)


def write_json(path, value):
    write_atomic(path, json.dumps(value, indent=2, ensure_ascii=False))


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def settings():
    """Small choices kept between openings, such as having seen the tour. Empty when there are none or the file is damaged."""
    try:
        return dict(read_json(os.path.join(data_dir(), "settings.json")))
    except (OSError, ValueError, TypeError):
        return {}


def write_settings(**changes):
    write_json(os.path.join(data_dir(), "settings.json"), {**settings(), **changes})


@contextlib.contextmanager
def lock(path, wait=30):
    """Only one program or thread at a time. The system frees it if a program dies."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, "a+b")
    try:
        end = time.time() + wait
        while True:
            try:
                f.seek(0)
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > end:
                    raise AppError("Another save is still running in this folder. Try again when it finishes.")
                time.sleep(0.05)
        try:
            yield
        finally:
            f.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_UN)
    finally:
        f.close()


TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg")      # python packaging/get_ffmpeg.py fills this folder


def tool(name):
    """ffmpeg or ffprobe: the one that comes with the app, or the one on this computer. None when there is neither."""
    own = os.path.join(TOOLS, name + ".exe")
    return own if sys.platform == "win32" and os.path.isfile(own) else shutil.which(name)


def probe(path):
    """Length and frame rate from ffprobe, or an empty dict when it isn't installed or can't read the file."""
    exe = tool("ffprobe")
    if not exe:
        return {}
    try:
        out = subprocess.run([exe, "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0", "-show_entries",
                              "stream=avg_frame_rate,width,height:format=duration", "-of", "json", path],
                             capture_output=True, timeout=20, stdin=subprocess.DEVNULL, **NO_WINDOW).stdout
        d = json.loads(out)
        s = (d.get("streams") or [{}])[0]
        num, _, den = s.get("avg_frame_rate", "0/1").partition("/")
        fps = float(num) / float(den or 1) if float(den or 1) else 0
        info = {"duration": round(float(d["format"]["duration"]), 3), "width": s.get("width"), "height": s.get("height")}
        if fps:
            info["fps"] = round(fps, 4)
        return info
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {}


def clock(seconds):
    """12.34 -> 0:12.3, the way times are written everywhere in the app."""
    tenths = int(round(max(0, float(seconds or 0)) * 10))
    return f"{tenths // 600}:{tenths % 600 // 10:02d}.{tenths % 10}"
