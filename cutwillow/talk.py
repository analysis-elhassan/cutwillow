"""Talk instead of typing. whisper.cpp turns a short recording into text on this computer; the recording is never saved or sent."""
import array, io, os, re, subprocess, sys, wave
from .files import NO_WINDOW, AppError

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "speech")      # python packaging/get_speech.py fills this folder
TOOL, MODEL = os.path.join(HERE, "whisper-cli.exe"), os.path.join(HERE, "model.bin")
RATE, LONGEST = 16000, 125      # sounds per second, and seconds


def ready():
    return sys.platform == "win32" and os.path.isfile(TOOL) and os.path.isfile(MODEL)


def write_down(pcm):
    """The words in a recording: 16-bit mono sound at 16,000 per second."""
    if not ready():
        raise AppError("The speech tool isn't here. Press Windows + H to talk instead.")
    if len(pcm) % 2 or len(pcm) > RATE * 2 * LONGEST:
        raise AppError("That recording is too long. Talk for up to two minutes at a time.")
    if len(pcm) < RATE // 2 or max(map(abs, array.array("h", pcm))) < 200:      # under a quarter of a second, or silence
        return ""
    box = io.BytesIO()
    with wave.open(box, "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm)
    # A note is a sentence or two; looking at 15 seconds instead of 30 makes the answer come sooner.
    short = ["-ac", "768"] if len(pcm) < RATE * 2 * 14 else []
    threads = str(min(8, max(2, (os.cpu_count() or 4) // 2)))
    try:
        r = subprocess.run([TOOL, "-m", "model.bin", "-f", "-", "-otxt", "-of", "-", "-l", "auto", "-nt", "-np", "-t", threads, *short],
                           input=box.getvalue(), capture_output=True, cwd=HERE, timeout=180, **NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        r = None
    if r is None or r.returncode:
        raise AppError("Your words couldn't be written down. Try again, or press Windows + H to talk.")
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|♪", " ", r.stdout.decode("utf-8", "replace"))      # [BLANK_AUDIO], (door closes)
    return " ".join(text.split())
