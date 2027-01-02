"""Requests worth reusing, with {blanks} to fill in. One that starts from a saved version is a template."""
import os, re, time, uuid
from . import history
from .files import AppError, data_dir, lock, read_json, write_json
from .project import SECRET_TEXT

BLANK = re.compile(r"\{([^{}\n]{1,40})\}")


def _path():
    return os.path.join(data_dir(), "library.json")


def items():
    try:
        return read_json(_path())["items"]
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError):
        raise AppError(f"The library file can't be read: {_path()}. Nothing in it was changed.")


def _change(edit):
    with lock(_path() + ".lock"):
        now = items()
        edit(now)
        write_json(_path(), {"format": 1, "items": now})
        return now


def blanks(text):
    return list(dict.fromkeys(b.strip() for b in BLANK.findall(text)))


def find(name):
    for x in items():
        if name in (x["id"],) or name.strip().lower() == x["name"].lower():
            return x
    raise AppError(f"Nothing called '{name}' is in the library.")


def add(name, text, source=None):
    """source: (folder, key, number) of the version a template starts from."""
    name, text = (name or "").strip(), (text or "").strip()
    if not name or not text:
        raise AppError("Give it a name and write the request.")
    if SECRET_TEXT.search(text.encode("utf-8", "replace")):
        raise AppError("The text seems to contain a password or key. Take it out first.")
    x = {"id": uuid.uuid4().hex[:8], "name": name, "text": text, "created": time.time()}
    if source:
        folder, key, number = os.path.abspath(source[0]), source[1], int(source[2])
        history.version(folder, key, number)      # it must exist
        title = next(h["title"] for h in history.videos(folder) if h["key"] == key)
        x["from"] = {"folder": folder, "key": key, "number": number, "title": title}

    def edit(now):
        if any(y["name"].lower() == name.lower() for y in now):
            raise AppError(f"The library already has '{name}'. Choose another name.")
        now.append(x)
    _change(edit)
    return x


def remove(name):
    x = find(name)
    _change(lambda now: now.__setitem__(slice(None), [y for y in now if y["id"] != x["id"]]))
    return x


def fill(text, values):
    values = {k.strip().lower(): str(v).strip() for k, v in (values or {}).items()}
    empty = [b for b in blanks(text) if not values.get(b.lower())]
    if empty:
        raise AppError("Fill in: " + ", ".join(empty))
    return BLANK.sub(lambda m: values[m[1].strip().lower()], text)


def use(name, values=None, title=None, to=None, command="cutwillow"):
    """-> {request, video}. A template first makes its own copy of the project to work in."""
    x = find(name)
    asked = fill(x["text"], values)
    src = x.get("from")
    if not src:
        return {"request": asked, "video": None}
    if not os.path.isdir(src["folder"]):
        raise AppError(f"This template starts from {src['title']} V{src['number']}, but the folder {src['folder']} isn't there any more.")
    video, key, record = history.fork(src["folder"], src["key"], src["number"], to, title or f"{x['name']} {time.strftime('%Y-%m-%d')}")
    return {"request": request(video, key, record, asked, command), "video": video}


def request(video, key, record, asked, command):
    """The message for an assistant that starts a new video from an earlier one."""
    folder, src = os.path.dirname(video), record["from"]
    home = history.project_folder(folder, key)
    lines = [f'Please make a new video from the copy in "{home or folder}".',
             f'It is a copy of {src["title"]} V{src["number"]}. Work only in this copy and keep everything that I don\'t mention the same.', "",
             "What I want:", asked, ""]
    if not home:
        lines += ["Only the finished video was kept with that version, not its project files, so edit from the video itself.", ""]
    story = [p.replace("\n", " ") for s in record.get("lineage") or [] for p in s["prompts"]]
    if story:
        lines += ["For background, these earlier requests shaped the original, oldest first. Don't redo them:"] + [f"- {p}" for p in story[-20:]] + [""]
    from . import rules
    if found := rules.shown(folder, key)["rules"]:
        lines += ["My rules, for every version:"] + [f"- {r['ask']}" for r in found] + [""]
    lines += [f'Render to a new file in "{folder}" and don\'t overwrite the video there. Then keep it as a version with Cutwillow.',
              f"Run this first for the exact commands (in PowerShell, put & in front): {command} guide", f'This video\'s history key is "{key}".']
    return "\n".join(lines)
