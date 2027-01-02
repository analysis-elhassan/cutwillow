"""A small sample film with three versions, for the tour. It is made in the app's own folder, away from your videos."""
import os, re, shutil, time
from . import history, notes
from .files import data_dir, settings, write_settings
from .project import free_name

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample")
NAME, KEY = "Sample film", "river-film"


def inside(path):
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.join(data_dir(), NAME)))


def _build(folder):
    def add(n, **kw):
        path = os.path.join(folder, f"River film - rev {n}.mp4")
        shutil.copyfile(os.path.join(HERE, f"{n}.mp4"), path)
        history.save(path, made_by="Claude", project=False, **kw)
        return path
    one = add(1, new=True, title="River film", summary="First cut")
    for seconds, text in ((2, "The title is too small to read on a phone"), (9.5, "This part drags, trim about three seconds"), (13, "Hold the ending a little longer")):
        found = notes.add(one, text, seconds)
    ids = {n["seconds"]: n["id"] for n in found}
    add(2, video=KEY, prompts=["Make the title readable on a phone and tighten the slow part."], summary="Bigger title, three seconds shorter",
        changes=[f"0:00-0:03 Title is almost twice as large (fixes {ids[2]})", f"0:09 cut 3s: the slow stretch (fixes {ids[9.5]})"])
    add(3, video=KEY, prompts=["Add a caption for the first line, and make the colors feel more like autumn."], summary="Caption and warmer colors",
        changes=["0:00-0:11 Warmer colors", "0:03-0:06 Caption for the first line"])


def ready():
    """The newest version of the sample. Made the first time; after that, whatever you did in it is still there."""
    home = os.path.join(data_dir(), NAME)
    path = os.path.join(home, "River film - rev 3.mp4")
    if os.path.isfile(path) and len(history.versions(home, KEY)) >= 3:
        return path
    if os.path.exists(home):      # half gone: start a new one and leave the rest alone
        home = free_name(home)
    tmp = f"{home}.part-{time.time_ns()}"
    os.makedirs(tmp)
    try:
        _build(tmp)
        os.rename(tmp, home)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return os.path.join(home, "River film - rev 3.mp4")


def seen():
    return bool(settings().get("toured"))


def done():
    write_settings(toured=True)


def shown():
    """The small tours and the news that were already seen."""
    had = settings().get("shown")
    return [x for x in had if isinstance(x, str)] if isinstance(had, list) else []


def show(name):
    if re.fullmatch(r"[a-z0-9.-]{1,40}", str(name)) and name not in shown():
        write_settings(shown=[*shown(), name][-60:])
