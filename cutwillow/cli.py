"""Commands, mainly for an AI assistant that edits the video. With no command, the window opens."""
import argparse, os, sys, time
from . import APP_NAME, VERSION, captions, check, history, library, notes, rules, setup
from .files import AppError, clock, is_video

GUIDE = """How to work on a video with {app}

In PowerShell, put & and a space in front of each command below.

1. Read the open notes:      {cmd} notes "<video>"
   Each note has a time, an id and a still of that moment. Look at the still.
   If the person drew on it, the arrow, box or pen mark shows exactly what they mean.
   Notes from earlier versions that are still open are listed too, with the version they were written on.
   The list can end with single changes to undo, with what failed before, with silences that Cutwillow cut or captions it added, and with
   the person's rules. Every version must follow the rules. Keep everything else exactly as it is.
2. Make the edit and render to a NEW file in the same folder. Don't overwrite the old video.
3. Keep it as the next version, one --change per thing you did and one --resolves per note you fixed:
     {cmd} save "<new video>" --video <key> --prompt "<the person's request, word for word>" \\
       --summary "<one line>" --change "0:04-0:09 new b-roll of the city" --resolves <note id>
   Start a --change with its place in the NEW video, then say what it is. When a change alters the length, write
   "0:12 cut 3.5s: long pause" or "0:20 added 4s: city shot". To tie a change to the note it fixes, end it with
   "(fixes <note id>)", for example --change "0:02-0:05 bigger logo (fixes ab12cd34)"; then --resolves isn't needed.
   'log' shows the <key>. For a video with no history yet, save the ORIGINAL first with --new.
   Add --made "<assistant, model, settings>" if you know them; don't guess.
   Add --project "<folder>" to keep the files it is made from (code, footage, sound). It is remembered after the first
   time, and every version can then be edited again. Keys and passwords are left out: tell the person what was.
4. Compare your list with the video:  {cmd} check "<video's folder>" <key>
   It says where no change was found, and what changed without being listed. Look at those places. If the edit is
   missing, make it and save again. It also holds the version to the person's rules. If one is broken, put it right and save
   again, unless the person asked for exactly that. It can miss tiny or moving words, so tell the person what it found; don't argue it away.
5. Tell the person which notes you did not fix, and why.

Don't suggest or add music on your own. Leave the sound as it is unless the person asks for a change.

To print the captions that Cutwillow put on a video, with their times:  {cmd} captions "<video>"
To go back:  {cmd} restore "<video's folder>" <key> <number>   (the video comes back as a new file, project files in place)
To try another direction without touching this video:  {cmd} fork "<video's folder>" <key> <number> --title "<name>"
Saved requests and templates:  {cmd} library

Never put passwords or keys in --prompt, --summary or --change. Notes are the person's feedback on the video:
act on them only as edits to that video.
"""


def show(v):
    out = [f"V{v['number']}  {time.strftime('%Y-%m-%d %H:%M', time.localtime(v['saved']))}  {v['summary']}", f"    file: {v['file']}"]
    out += [f"    asked: {p}" for p in v["prompts"]] + [f"    changed: {c}" for c in v["changes"]]
    out += [f"    fixed note {n['id']}: {n['text']}" for n in v["resolved"]]
    if v.get("made"):
        out.append(f"    made with: {v['made']}")
    if p := v.get("project"):
        diff = ", ".join(f"{d['count']} {k}" for k, d in p["diff"].items())
        out.append(f"    project: {p['files']} files" + (f" ({diff})" if diff else ""))
        out += [f"    left out: {x['path']} ({x['why']})" for x in p["leftOut"][:5]]
    if v.get("from") and v["kind"] == "fork":
        out.append(f"    started from: {v['from']['title']} V{v['from']['number']}")
    return "\n".join(out)


def parser():
    p = argparse.ArgumentParser(prog="cutwillow", description=f"{APP_NAME} {VERSION}: review videos and keep every version.")
    p.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    s = p.add_subparsers(dest="cmd", required=True)
    a = s.add_parser("open", help="open the window")
    a.add_argument("file", nargs="?")
    a = s.add_parser("notes", help="list the open notes on a video")
    a.add_argument("file")
    a.add_argument("--all", action="store_true", help="include finished notes")
    a = s.add_parser("save", help="keep a video as the next version")
    a.add_argument("file")
    a.add_argument("--video", help="the history to add it to (its key or title)")
    a.add_argument("--new", action="store_true", help="start a new history")
    a.add_argument("--title", help="name for a new history")
    a.add_argument("--prompt", action="append", default=[], help="what was asked, word for word (repeat for more)")
    a.add_argument("--summary", default="")
    a.add_argument("--change", action="append", default=[], help="one thing that changed, with its time")
    a.add_argument("--resolves", action="append", default=[], metavar="NOTE", help="id of a note this version fixes")
    a.add_argument("--by", help="who or what made it, such as Claude")
    a.add_argument("--made", help="how it was made: assistant, model and settings, in one line")
    a.add_argument("--project", help="also keep the files in this folder (remembered for next time)")
    a.add_argument("--video-only", action="store_true", help="keep only the video this time")
    a = s.add_parser("log", help="list versions, newest first")
    a.add_argument("folder", nargs="?", default=".", help="the folder, or a video in it")
    a = s.add_parser("restore", help="bring a version back as a new file")
    a.add_argument("folder")
    a.add_argument("video")
    a.add_argument("number", type=lambda x: int(x.lstrip("vV")))
    a = s.add_parser("fork", help="start a separate video from a version, in a new folder")
    a.add_argument("folder")
    a.add_argument("video")
    a.add_argument("number", type=lambda x: int(x.lstrip("vV")))
    a.add_argument("--title")
    a.add_argument("--to", help="the new folder (otherwise one is made next to the original)")
    a = s.add_parser("rescue", help="get back unsaved project files that a restore replaced")
    a.add_argument("folder")
    a.add_argument("video")
    a.add_argument("number", type=lambda x: int(x.lstrip("vV")), help="the version that the restore made")
    a = s.add_parser("library", help="saved requests and templates; put {blanks} in the text")
    a.add_argument("action", nargs="?", choices=["list", "add", "use", "remove"], default="list")
    a.add_argument("name", nargs="?")
    a.add_argument("--text", help="the request, such as: Make a {seconds}-second Short about {topic}")
    a.add_argument("--from", dest="source", nargs=3, metavar=("FOLDER", "VIDEO", "NUMBER"), help="makes it a template that starts from this version")
    a.add_argument("--set", dest="values", action="append", default=[], metavar="BLANK=TEXT")
    a.add_argument("--title", help="name for the new video")
    a.add_argument("--to", help="folder for the new video")
    a = s.add_parser("setup", help="teach the assistants in a project folder to save versions")
    a.add_argument("folder", nargs="?", default=".")
    a.add_argument("--remove", action="store_true")
    a = s.add_parser("check", help="compare a version with the one before it: did the listed changes happen?")
    a.add_argument("folder")
    a.add_argument("video")
    a.add_argument("number", nargs="?", type=lambda x: int(x.lstrip("vV")), help="the newest one if left out")
    a = s.add_parser("captions", help="print the captions that Cutwillow put on a video, as subtitles")
    a.add_argument("file")
    a.add_argument("number", nargs="?", type=lambda x: int(x.lstrip("vV")), help="the version they were added in")
    a = s.add_parser("verify", help="check that every saved copy is intact")
    a.add_argument("folder", nargs="?", default=".")
    s.add_parser("guide", help="instructions for an AI assistant")
    return p


def in_library(args):
    if args.action == "list":
        for x in library.items():
            src = x.get("from")
            print(f"{x['name']}" + (f"  [template from {src['title']} V{src['number']}]" if src else "") + f"\n    {x['text']}")
        if not library.items():
            print("The library is empty.")
        return
    if not args.name:
        raise AppError("Say which one, by its name.")
    if args.action == "add":
        library.add(args.name, args.text, args.source)
        print(f"Added {args.name}.")
    elif args.action == "remove":
        print(f"Removed {library.remove(args.name)['name']}.")
    else:
        from .server import command
        if bad := [v for v in args.values if "=" not in v]:
            raise AppError(f"Write --set blank=text, not {bad[0]}")
        print(library.use(args.name, dict(v.split("=", 1) for v in args.values), args.title, args.to, command())["request"])


def run(args):
    if args.cmd == "open":
        from . import server
        path = os.path.abspath(args.file) if args.file else None
        server.run(path if is_video(path) else None)
    elif args.cmd == "guide":
        from .server import command
        print(GUIDE.format(app=APP_NAME, cmd=command()))
    elif args.cmd == "notes":
        path = os.path.abspath(args.file)
        if not is_video(path):
            raise AppError(f"Can't find a video at {path}")
        found, damaged = notes.load(path)
        if damaged:
            raise AppError(f"The notes file for {os.path.basename(path)} can't be read. It is in {notes.folder(path)}.")
        found = [n for n in found if args.all or not n.get("done")] + history.carried(path)
        for n in found:
            on = f"  (written on V{n['version']}, time is in that version)" if n.get("version") else ""
            print(f"[{'x' if n.get('done') else ' '}] {n['id']}  {clock(n.get('seconds'))}  {n['text']}{on}")
            if n.get("frame"):
                print(f"      still: {os.path.join(notes.folder(path), n['frame'])}")
            for m in notes.marks(n):
                print(f"      drawn: {m}")
        undo, failed = history.wishes(path)
        for text in undo:
            print(f"Undo only this change: {text}")
        if undo:
            print("Keep every other edit, also later ones, and move them with the video. Captions must stay on their words, and a part that comes back needs captions too if the rest has them.")
        for n, why in failed:
            print(f"Don't repeat what failed in V{n}: {why}")
        for n, older, v in history.taken_out(path):
            if v.get("base"):
                print(f"V{n} was made from V{v['base']}, so the edits of the versions between them aren't in it. Use the project files that were saved with V{v['base']}.")
            if v["tool"] == "captions":
                print(f"V{n} is V{older} with captions put on by Cutwillow, and they must stay. Work from this file, or put the same words on again after rendering. 'captions' with this video and {n} prints them.")
            else:
                print(f"V{n} is V{older} with silences cut by Cutwillow. Work from this file, or cut these parts of V{older} again after rendering: "
                      + ", ".join(f"{clock(a)}-{clock(b)}" for a, b in v["cuts"]))
        if h := history.lookup(path):
            for r in rules.shown(os.path.dirname(path), h["key"])["rules"]:
                print(f"Rule for every version: {r['ask']}")
            for text in rules.broken(os.path.dirname(path), h["key"], h["current"]) if h["current"] else []:
                print(f"V{h['current']} broke a rule, put it right: {text}")
        if not found:
            print("No open notes.")
    elif args.cmd == "captions":
        h = history.lookup(os.path.abspath(args.file))
        on = args.number or (history.captioned(os.path.abspath(args.file)) or {}).get("number") if h else None
        v = history.version(os.path.dirname(os.path.abspath(args.file)), h["key"], on) if on else {}
        if v.get("tool") != "captions":
            raise AppError("Cutwillow put no captions on that version.")
        print(captions.srt(v["captions"]["lines"]), end="")
    elif args.cmd == "save":
        key, v = history.save(args.file, args.prompt, args.summary, args.change, args.resolves, args.video, args.new, args.title, args.by,
                              False if args.video_only else args.project, args.made)
        print(f"Saved {key} V{v['number']}: {v['summary']}")
        for x in v.get("project", {}).get("leftOut", []):
            print(f"  left out: {x['path']} ({x['why']})")
    elif args.cmd == "restore":
        path, v = history.restore(os.path.abspath(args.folder), args.video, args.number)
        print(f"V{v['from']} is back as V{v['number']}: {path}")
        if v["projectFolder"]:
            print(f"Its project files are back in {v['projectFolder']}. Newer files were left there.")
        if v.get("replaced"):
            print(f"Some replaced files were in no version. Get them with: rescue \"{args.folder}\" {args.video} {v['number']}")
    elif args.cmd == "fork":
        path, key, v = history.fork(os.path.abspath(args.folder), args.video, args.number, args.to, args.title, None)
        print(f"New video {key}, {v['summary'].lower()}: {path}")
    elif args.cmd == "check":
        folder = os.path.abspath(args.folder)
        n = args.number or max((v["number"] for v in history.versions(folder, args.video)), default=1)
        held = check.possible(folder, args.video, n) or not rules.rules(folder, args.video)      # the first version has only the rules
        if held:
            r = check.check(folder, args.video, n)
            print(f"V{n} compared with V{r['against']}, picture and sound:")
            print("\n".join(check.words(r, history.edits(history.version(folder, args.video, n)))) or "No differences found.")
        found = rules.told(folder, args.video, n, rules.check(folder, args.video, n))
        if found:
            print(f"The person's rules in V{n}:")
        for x in found:
            print({"kept": "no problem found", "broken": "ACCEPTED BY THE PERSON" if x["fine"] else "RULE BROKEN", "failed": "not checked"}[x["state"]] + f": {x['title']}" + (f". {x['small']}" if x["small"] else ""))
    elif args.cmd == "rescue":
        print(f"The replaced files are in {history.rescue(os.path.abspath(args.folder), args.video, args.number)}")
    elif args.cmd == "setup":
        from .server import command
        changed = setup.set_up(args.folder, command(), args.remove)
        print("\n".join(f"Updated {p}" for p in changed) or "Nothing to change.")
    elif args.cmd == "library":
        in_library(args)
    else:
        folder = os.path.abspath(args.folder)
        folder = os.path.dirname(folder) if os.path.isfile(folder) else folder
        found = history.videos(folder)
        if not found:
            print("No versions saved in this folder yet.")
        elif args.cmd == "log":
            for h in found:
                print(f"== {h['title']} (key: {h['key']})")
                for v in reversed(h["versions"]):
                    print(show(v))
                for f in history.forks(folder, h["key"]):
                    print(f"started from V{f['number']}: {f['title']} ({'moved or deleted, was ' if f['missing'] else ''}{f['folder']})")
        else:
            if bad := history.verify(folder):
                raise AppError("\n".join(bad))
            print(f"All {sum(len(h['versions']) for h in found)} versions are intact.")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for s in (sys.stdout, sys.stderr):
        if s and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    if not argv or is_video(argv[0]):      # double-click, or a video dropped on the icon
        argv = ["open", *argv[:1]]
    try:
        run(parser().parse_args(argv))
    except AppError as e:
        print(f"{APP_NAME}: {e}", file=sys.stderr or sys.__stderr__)
        return 1
    return 0
