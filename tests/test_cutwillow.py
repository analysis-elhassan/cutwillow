"""Run: python -m unittest discover -s tests   (the tests that compare videos need ffmpeg)"""
import base64, contextlib, hashlib, io, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.parse, urllib.request
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cutwillow import captions, check, cli, files, history, library, notes, project, rules, server, setup, silence, styles, talk, update
from cutwillow.files import AppError


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = os.path.join(t.name, "My vidéos & cuts")
        os.mkdir(self.dir)
        p = mock.patch.dict(os.environ, {"CUTWILLOW_DATA": os.path.join(t.name, "data")})
        p.start()
        self.addCleanup(p.stop)

    def video(self, name="Cut.mp4", data=b"one"):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def bytes(self, path):
        with open(path, "rb") as f:
            return f.read()


class Notes(Base):
    def test_opens_frame_notes_files_and_keeps_unknown_fields(self):
        v = self.video()
        p = os.path.join(self.dir, "Review Notes", "Cut - notes.json")
        files.write_json(p, {"video": "Cut.mp4", "path": v, "duration": 4, "extra": 1,
                             "notes": [{"id": "a", "seconds": 1, "time": "0:01.0", "text": "old", "done": False, "frame": None, "mine": 2}]})
        notes.add(v, "new", 0.5, base64.b64encode(b"jpg").decode())
        d = files.read_json(p)
        self.assertEqual([n["text"] for n in d["notes"]], ["new", "old"])
        self.assertEqual((d["extra"], d["notes"][1]["mine"], d["duration"]), (1, 2, 4))
        self.assertEqual(self.bytes(os.path.join(self.dir, "Review Notes", d["notes"][0]["frame"])), b"jpg")

    def test_damaged_file_is_reported_and_kept(self):
        v = self.video()
        p = os.path.join(self.dir, "Review Notes", "Cut - notes.json")
        files.write_atomic(p, '{"notes": [{"id"')
        self.assertEqual(notes.load(v), ([], True))
        notes.add(v, "hello", 1)
        kept = [f for f in os.listdir(os.path.dirname(p)) if ".damaged-" in f]
        self.assertEqual(self.bytes(os.path.join(os.path.dirname(p), kept[0])), b'{"notes": [{"id"')
        self.assertEqual(len(notes.load(v)[0]), 1)

    def test_same_name_different_type_do_not_share_notes(self):
        a, b = self.video("Cut.mp4"), self.video("Cut.mov")
        notes.add(a, "for mp4", 1)
        self.assertEqual(notes.load(b), ([], False))
        notes.add(b, "for mov", 1)
        self.assertEqual([notes.load(x)[0][0]["text"] for x in (a, b)], ["for mp4", "for mov"])

    def test_many_writers_lose_nothing(self):
        v = self.video()
        ts = [threading.Thread(target=notes.add, args=(v, f"n{i}", i)) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(notes.load(v)[0]), 12)

    def test_a_drawing_reaches_the_assistant_in_words(self):
        v = self.video()
        n = notes.add(v, "too small", 1, drawing=[{"tool": "box", "points": [[0.8, 0.5], [0.25, -3]]},
                                                  {"tool": "arrow", "points": [[0, 0], [0.5, 0.123456]]}])[0]
        self.assertEqual(n["drawing"][0]["points"], [[0.8, 0.5], [0.25, 0]])
        self.assertEqual(notes.marks(n), ["box from 25% to 80% across, 0% to 50% down", "arrow pointing at 50% from the left, 12% from the top"])
        md = self.bytes(os.path.join(self.dir, "Review Notes", "Cut - notes.md")).decode()
        self.assertIn("(drawn on the still: box from 25%", md)
        self.assertNotIn("drawing", notes.add(v, "plain", 2)[1])
        with self.assertRaises(files.AppError):
            notes.add(v, "x", 1, drawing=[{"tool": "stamp", "points": [[0, 0], [1, 1]]}])
        self.assertEqual(len(notes.load(v)[0]), 2)

    def test_clock_rounds_into_the_next_minute(self):
        self.assertEqual([files.clock(x) for x in (0, 9.94, 59.96, 61.2)], ["0:00.0", "0:09.9", "1:00.0", "1:01.2"])


class History(Base):
    def test_overwritten_file_can_be_brought_back_exactly(self):
        v = self.video(data=b"first")
        key, _ = history.save(v)
        self.video(data=b"second!")
        self.assertIsNone(history.lookup(v)["current"])
        history.save(v, ["shorter intro"], changes=["0:01 cut the pause"])
        dest, r = history.restore(self.dir, key, 1)
        self.assertEqual(self.bytes(dest), b"first")
        self.assertEqual(self.bytes(v), b"second!")
        self.assertEqual((r["number"], r["kind"], r["from"]), (3, "restore", 1))
        self.assertEqual(history.lookup(dest)["current"], 3)
        self.assertEqual(history.version(self.dir, key, 2)["prompts"], ["shorter intro"])
        self.assertEqual(sum(len(f) for _, _, f in os.walk(os.path.join(self.dir, ".cutwillow", "objects"))), 2)
        again, _ = history.restore(self.dir, key, 3)
        self.assertEqual(os.path.basename(again), "Cut (V4, from V3).mp4")

    def test_later_version_needs_a_prompt_and_a_change(self):
        v = self.video()
        history.save(v)
        with self.assertRaisesRegex(files.AppError, "Say what was asked"):
            history.save(v)
        with self.assertRaisesRegex(files.AppError, "Nothing changed"):
            history.save(v, ["again"])
        self.assertEqual(len(history.lookup(v)["versions"]), 1)

    def test_unrelated_video_is_never_guessed_into_a_history(self):
        history.save(self.video("A.mp4"))
        b = self.video("B.mp4", b"bee")
        with self.assertRaisesRegex(files.AppError, "--video a, or --new"):
            history.save(b, ["x"])
        self.assertEqual(history.save(b, new=True)[0], "b")

    def test_saving_a_fix_closes_the_note_on_the_earlier_file(self):
        a = self.video("Rev 1.mp4")
        history.save(a, title="Episode 21")
        n = notes.add(a, "logo too small", 2)[0]
        b = self.video("Rev 2.mp4", b"two")
        with self.assertRaisesRegex(files.AppError, "No note with id nope"):
            history.save(b, ["fix"], resolves=["nope"], video="episode-21")
        _, r = history.save(b, ["fix my notes"], resolves=[n["id"]], video="Episode 21")
        self.assertEqual((r["number"], r["resolved"][0]["text"]), (2, "logo too small"))
        after = notes.load(a)[0][0]
        self.assertEqual((after["done"], after["fixedIn"]), (True, 2))

    def test_changes_get_a_place_a_length_and_a_note(self):
        want = {"0:04-0:09 new b-roll": (4, 9, "new b-roll", None), "1:02.5 – 1:03 logo": (62.5, 63, "logo", None), "0:12 cut 3.5s: pause": (12, 12, "cut 3.5s: pause", -3.5),
                "20s added 4 seconds of city": (20, 20, "added 4 seconds of city", 4), "1:00:01 end": (3601, 3601, "end", None),
                "warmer colors": (None, None, "warmer colors", None), "3 new shots": (None, None, "3 new shots", None), "cut the pause": (None, None, "cut the pause", None)}
        for text, (start, end, label, shift) in want.items():
            c = history.parse_change(text)
            self.assertEqual((c.get("start"), c.get("end"), c["label"], c.get("shift"), c["text"]), (start, end, label, shift, text))
        with self.assertRaisesRegex(files.AppError, "ends before"):
            history.parse_change("0:09-0:04 x")
        a = self.video("Rev 1.mp4")
        history.save(a)
        n = notes.add(a, "logo too small", 2)[0]
        r = history.save(self.video("Rev 2.mp4", b"two"), ["fix"], video="rev-1", changes=[f"0:02-0:05 bigger logo (fixes {n['id']})"])[1]
        self.assertEqual((r["changes"], r["edits"][0]["note"], r["resolved"][0]["id"]), (["0:02-0:05 bigger logo"], n["id"], n["id"]))
        self.assertTrue(notes.load(a)[0][0]["done"])
        with mock.patch.object(history, "probe", return_value={"duration": 5}), self.assertRaisesRegex(files.AppError, "times in the new video"):
            history.save(self.video("Rev 3.mp4", b"3"), ["x"], video="rev-1", changes=["0:50 late"])
        del r["edits"]      # as 0.3.0 saved it
        self.assertEqual(history.edits(r)[0]["start"], 2)

    def test_open_notes_follow_the_line_of_versions(self):
        a = self.video("Cut.mp4")
        history.save(a)
        one = notes.add(a, "on V1, fixed", 1)[0]["id"]
        two = notes.add(a, "on V1, open", 2)[-1]["id"]
        history.save(self.video("Cut.mp4", b"two"), ["x"], resolves=[one])      # the same file is now V2
        three = notes.add(a, "on V2", 3)[-1]["id"]
        c = self.video("Rev 3.mp4", b"three")
        history.save(c, ["y"], video="cut")
        where = lambda: {n["id"]: n["version"] for n in history.placed_notes(self.dir, history.versions(self.dir, "cut"))}
        self.assertEqual(where(), {one: 1, two: 1, three: 2})
        self.assertEqual({n["id"] for n in history.carried(c)}, {two, three})
        back, _ = history.restore(self.dir, "cut", 1)
        self.assertEqual(history.chain(history.versions(self.dir, "cut"), 4), [4, 1])
        self.assertEqual({n["id"] for n in history.carried(back)}, {two})      # V2's note isn't about this one
        os.remove(a)
        self.assertEqual({n["id"] for n in history.carried(c)}, {two, three})

    def test_undo_a_change_from_an_earlier_version(self):
        for i, change in enumerate([[], ["0:00 cut 3s: first sentence"], ["0:00-0:13 captions"]]):
            last = self.video(f"Cut {i}.mp4", b"%d" % i)
            history.save(last, ["x"], changes=change, video="cut" if i else None, new=not i, title="Cut" if not i else None)
        history.mark(self.dir, "cut", 3, earlier=[[2, 0], [2, 0], [2, 5], [3, 0], [9, 0], "x", [2]])
        self.assertEqual(history.marks(self.dir, "cut"), {3: {"mark": None, "why": "", "undo": [], "earlier": [[2, 0]]}})
        self.assertEqual(history.wishes(last)[0], ["0:00 cut 3s: first sentence (from V2, with the time it had there)"])
        new = self.video("Cut 3.mp4", b"3")
        history.save(new, ["x"], changes=["0:00 added 3s: first sentence"], video="cut")
        self.assertEqual(history.wishes(new)[0], [])      # done: it isn't asked again
        back, _ = history.restore(self.dir, "cut", 1)
        history.mark(self.dir, "cut", 5, earlier=[[2, 0]])      # V2 is no longer part of this one
        self.assertEqual(history.wishes(back)[0], [])

    def test_marks_and_undo_requests(self):
        a = self.video("Cut.mp4")
        history.save(a)
        b = self.video("Rev 2.mp4", b"two")
        history.save(b, ["x"], changes=["0:01 bigger title", "0:02 warmer"], video="cut", made="Some assistant, title 138")
        history.mark(self.dir, "cut", 1, "best")
        history.mark(self.dir, "cut", 1, "bad", "too  slow")
        history.mark(self.dir, "cut", 2, "best", "ignored", [1, 1, 9, "x"])
        self.assertEqual(history.marks(self.dir, "cut"), {1: {"mark": "bad", "why": "too slow", "undo": [], "earlier": []}, 2: {"mark": "best", "why": "", "undo": [1], "earlier": []}})
        self.assertEqual(history.wishes(b), (["0:02 warmer"], [(1, "too slow")]))
        self.assertEqual(history.versions(self.dir, "cut")[1]["made"], "Some assistant, title 138")
        history.mark(self.dir, "cut", 1, "best")      # only one version is the best
        self.assertEqual([m["mark"] for m in history.marks(self.dir, "cut").values()], ["best", None])
        for bad in (dict(mark="good"), dict(mark="bad", why="sk-" + "a1B2" * 12)):
            with self.assertRaises(files.AppError):
                history.mark(self.dir, "cut", 1, **bad)
        with open(history._marks_path(self.dir, "cut"), "w") as f:
            f.write("{broken")
        self.assertEqual(history.marks(self.dir, "cut"), {})

    def test_damaged_saved_copy_is_found_and_not_restored(self):
        v = self.video()
        key, r = history.save(v)
        with open(history.object_path(self.dir, r["sha256"]), "wb") as f:
            f.write(b"bad")
        self.assertEqual(len(history.verify(self.dir)), 1)
        with self.assertRaisesRegex(files.AppError, "damaged"):
            history.restore(self.dir, key, 1)
        self.assertEqual(sorted(f for f in os.listdir(self.dir) if f.endswith(".mp4")), ["Cut.mp4"])

    def test_full_disk_stops_before_writing(self):
        v = self.video()
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=1000)):
            with self.assertRaisesRegex(files.AppError, "Not enough disk space"):
                history.save(v)
        self.assertEqual(history.videos(self.dir), [])

    def test_two_saves_at_once_get_two_numbers(self):
        v = self.video()
        history.save(v)
        paths = [self.video(f"r{i}.mp4", b"r%d" % i) for i in range(5)]
        ts = [threading.Thread(target=history.save, args=(p, ["go"]), kwargs={"video": "cut"}) for p in paths]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual([x["number"] for x in history.versions(self.dir, "cut")], [1, 2, 3, 4, 5, 6])

    def test_history_from_an_early_build_still_opens(self):
        v = self.video()
        history.save(v)
        os.rename(os.path.join(self.dir, ".cutwillow"), os.path.join(self.dir, ".cutloom"))
        self.video(data=b"two")
        self.assertEqual(history.save(v, ["more"])[1]["number"], 2)
        self.assertEqual(history.verify(self.dir), [])
        self.assertFalse(os.path.exists(os.path.join(self.dir, ".cutwillow")))

    def test_keys_cannot_leave_the_folder(self):
        for bad in ("../x", "a/b", "..", "", "A"):
            with self.assertRaises(files.AppError):
                history.versions(self.dir, bad)


class CopiedFolder(Base):
    """A copy of a folder has the same files with new dates."""
    def copied(self, data):
        history.save(self.video("Cut 1.mp4", data), new=True)
        history.save(self.video("Cut 2.mp4", b"!" + data[1:]), ["brighter"], video="cut-1")
        self.copy = self.dir + " copy"
        shutil.copytree(self.dir, self.copy, copy_function=shutil.copyfile)
        for n in ("Cut 1.mp4", "Cut 2.mp4"):
            os.utime(os.path.join(self.copy, n), ns=(10**18, 10**18))
        return os.path.join(self.copy, "Cut 2.mp4")

    def test_it_does_not_look_changed_and_is_read_once(self):
        w = self.copied(b"a" * 1000)
        with mock.patch.object(history.hashlib, "sha256", wraps=history.hashlib.sha256) as read:
            d = server.describe(w)["history"]
            self.assertEqual((d["current"], [v["live"] for v in d["versions"]]), (2, [True, True]))
            self.assertEqual(server.describe(w)["history"]["current"], 2)
            self.assertEqual(read.call_count, 1)      # only the open video, and only the first time

    def test_a_real_change_of_the_same_size_is_still_seen(self):
        size = 3 << 20
        w = self.copied(b"a" * size)
        for at, whole in ((0, 0), (100_000, 1)):      # in a place that is compared first, and between those places
            with open(w, "r+b") as f:
                f.write(b"!" + b"a" * (size - 1))
                f.seek(at)
                f.write(b"X")
            os.utime(w, ns=(10**18 + at, 10**18 + at))
            with mock.patch.object(history.hashlib, "sha256", wraps=history.hashlib.sha256) as read:
                self.assertIsNone(history.lookup(w)["current"])
                self.assertEqual(read.call_count, whole)

    def test_a_video_with_its_own_date_is_never_read(self):
        v = self.video()
        history.save(v, new=True)
        with mock.patch.object(history, "_looks_same") as a, mock.patch.object(history, "_contents") as b:
            self.assertEqual(server.describe(v)["history"]["current"], 1)
        self.assertFalse(a.called or b.called)


class ProjectBase(Base):
    """A small project: a script, footage in a subfolder, and the finished video."""
    def setUp(self):
        super().setUp()
        self.put("make.py", b"title = 'One'")
        self.put("footage/clip.wav", b"sound")
        self.v = self.video("Cut.mp4", b"render one")
        self.key, self.v1 = history.save(self.v, project=self.dir)

    def put(self, rel, data):
        p = os.path.join(self.dir, *rel.split("/"))
        files.write_atomic(p, data)
        return p

    def tree(self, d):
        return {os.path.relpath(os.path.join(a, f), d).replace(os.sep, "/"): self.bytes(os.path.join(a, f))
                for a, _, fs in os.walk(d) for f in fs if ".cutwillow" not in a and "Review Notes" not in a}

    def second(self):
        self.put("make.py", b"title = 'Two, longer'")
        self.put("footage/new.wav", b"more sound")
        return history.save(self.video("Cut 2.mp4", b"render two"), ["longer title"], video=self.key)[1]


class Project(ProjectBase):
    def test_project_is_remembered_and_changes_are_listed(self):
        self.assertEqual((self.v1["project"]["files"], self.v1["project"]["diff"]), (3, {}))
        d = self.second()["project"]["diff"]
        self.assertEqual((d["added"]["paths"], d["changed"]["paths"]), (["Cut 2.mp4", "footage/new.wav"], ["make.py"]))
        self.assertNotIn("project", history.save(self.video("Cut 3.mp4", b"3"), ["x"], video=self.key, project=False)[1])

    def test_unchanged_files_are_not_read_again(self):
        with mock.patch.object(history, "_store", wraps=history._store) as copied:
            self.second()
        self.assertEqual(sorted(os.path.basename(c.args[1]) for c in copied.call_args_list), ["Cut 2.mp4", "Cut 2.mp4", "make.py", "new.wav"])

    def test_same_video_with_changed_project_is_a_version(self):
        with self.assertRaisesRegex(files.AppError, "Nothing changed"):
            history.save(self.v, ["again"])
        self.put("make.py", b"title = 'fixed'")
        self.assertEqual(history.save(self.v, ["tidy the script"])[1]["number"], 2)

    def test_keys_and_ignored_files_are_left_out(self):
        self.put(".env", b"X=1")
        self.put(".env.example", b"X=")
        self.put("settings.json", b'{"api_key": "abcdefghij0123456789klmn"}')
        self.put("node_modules/a.js", b"a")
        self.put("renders/frame.png", b"p")
        self.put("big.tmpdata", b"b")
        self.put(".cutwillowignore", b"# mine\nrenders/\n*.tmpdata\n")
        r = history.save(self.video("Cut 2.mp4", b"2"), ["x"], video=self.key)[1]
        kept = {f["path"] for f in history.project_files(self.dir, r)}
        self.assertEqual(kept, {".cutwillowignore", ".env.example", "Cut.mp4", "Cut 2.mp4", "footage/clip.wav", "make.py"})
        self.assertEqual({x["path"] for x in r["project"]["leftOut"]}, {".env", "settings.json"})
        with self.assertRaisesRegex(files.AppError, "password or key"):
            history.save(self.v, ["use ghp_" + "a1" * 18], video=self.key)

    def test_restore_puts_files_back_and_keeps_unsaved_work(self):
        self.second()
        self.put("make.py", b"unsaved work")
        self.put(".env", b"mine")
        dest, r = history.restore(self.dir, self.key, 1)
        t = self.tree(self.dir)
        self.assertEqual((self.bytes(dest), t["make.py"], t["footage/new.wav"], t[".env"], t["Cut 2.mp4"]),
                         (b"render one", b"title = 'One'", b"more sound", b"mine", b"render two"))
        self.assertEqual((r["number"], r["putBack"]), (3, ["make.py"]))
        out = history.rescue(self.dir, self.key, 3)
        self.assertEqual(self.bytes(os.path.join(out, "make.py")), b"unsaved work")
        self.assertEqual(history.verify(self.dir), [])
        history.restore(self.dir, self.key, 2)
        self.assertEqual(self.tree(self.dir)["make.py"], b"title = 'Two, longer'")
        self.assertNotIn("replaced", history.versions(self.dir, self.key)[-1])      # nothing unsaved this time
        self.assertEqual([d for d in os.listdir(self.dir) if "restore" in d], [])

    def test_failed_restore_changes_nothing(self):
        self.put("a.txt", b"old a")
        history.save(self.video("Cut 2.mp4", b"2"), ["x"], video=self.key)
        self.put("a.txt", b"new a")
        self.put("make.py", b"new make")
        before, real, calls = self.tree(self.dir), os.replace, []

        def stuck(a, b):
            if os.path.basename(b) == "make.py" and a.endswith(".new"):
                raise PermissionError(13, "in use", b)
            return real(a, b)
        with mock.patch("os.replace", stuck), self.assertRaisesRegex(files.AppError, "nothing was changed"):
            history.restore(self.dir, self.key, 2)
        self.assertEqual(self.tree(self.dir), before)
        self.assertEqual(len(history.versions(self.dir, self.key)), 2)

    def test_damaged_project_file_stops_a_restore(self):
        self.second()
        sha = next(f["sha256"] for f in history.project_files(self.dir, self.v1) if f["path"] == "make.py")
        with open(history.object_path(self.dir, sha), "wb") as f:
            f.write(b"bad")
        self.assertIn("make.py is damaged", history.verify(self.dir)[0])
        with self.assertRaisesRegex(files.AppError, "damaged"):
            history.restore(self.dir, self.key, 1)
        self.assertEqual(self.tree(self.dir)["make.py"], b"title = 'Two, longer'")

    def test_fork_is_separate_and_complete(self):
        self.second()
        before = self.tree(self.dir)
        path, key, r = history.fork(self.dir, self.key, 2, title="Summer: cut")
        new = os.path.dirname(path)
        self.assertEqual((os.path.basename(new), key, r["number"], r["kind"]), ("Summer cut", "summer-cut", 1, "fork"))
        self.assertEqual({k: v for k, v in self.tree(new).items()}, before)
        self.assertEqual(r["lineage"][0]["prompts"], ["longer title"])
        files.write_atomic(os.path.join(new, "make.py"), "changed in the fork")
        with open(os.path.join(new, "Next.mp4"), "wb") as f:
            f.write(b"next")
        history.save(os.path.join(new, "Next.mp4"), ["make it summer"], video=key)
        self.assertEqual(self.tree(self.dir), before)
        self.assertEqual(len(history.versions(self.dir, self.key)), 2)
        self.assertEqual([x["prompts"] for x in history.lineage(new, key, 2)], [["longer title"], ["make it summer"]])
        link = history.lookup(self.v)["forks"][0]
        self.assertEqual((link["id"], link["number"], link["folder"], link["missing"]), (r["from"]["id"], 2, new, False))
        up = os.path.dirname(self.dir)
        os.rename(up, up + " moved")      # both move together, so the link still works
        self.addCleanup(os.rename, up + " moved", up)
        there = lambda p: p.replace(up, up + " moved")
        self.assertFalse(history.forks(there(self.dir), self.key)[0]["missing"])
        os.rename(there(new), there(new) + "x")
        self.assertTrue(history.forks(there(self.dir), self.key)[0]["missing"])
        os.rename(there(new) + "x", there(new))

    def test_fork_places_that_are_refused(self):
        new = os.path.dirname(history.fork(self.dir, self.key, 1)[0])
        with self.assertRaisesRegex(files.AppError, "already exists"):
            history.fork(self.dir, self.key, 1, to=new)
        with self.assertRaisesRegex(files.AppError, "outside"):
            history.fork(self.dir, self.key, 1, to=os.path.join(self.dir, "inside"))

    def test_moved_project_and_odd_places(self):
        with self.assertRaisesRegex(files.AppError, "much more than one"):
            history.save(self.v, ["x"], project=os.path.expanduser("~"))
        moved = self.dir + " moved"
        os.rename(self.dir, moved)
        self.assertEqual(history.project_folder(moved, self.key), moved)
        for bad in ("../x", "/x", "C:/x", "a/../../x", "a\\b", ".git/config"):
            with self.assertRaises(files.AppError):
                project.safe_target(self.dir, bad)


class Library(ProjectBase):
    def test_blanks(self):
        library.add("Short", "Make a {seconds}-second Short about { topic }, {seconds} exactly")
        self.assertEqual(library.blanks(library.find("short")["text"]), ["seconds", "topic"])
        with self.assertRaisesRegex(files.AppError, "Fill in: topic"):
            library.use("Short", {"seconds": 30, "topic": " "})
        self.assertEqual(library.use("short", {"Seconds": 30, "topic": "a {b} \\1"})["request"], "Make a 30-second Short about a {b} \\1, 30 exactly")
        with self.assertRaisesRegex(files.AppError, "already has"):
            library.add("SHORT", "x")
        library.remove("Short")
        self.assertEqual(library.items(), [])

    def test_one_template_makes_two_separate_videos(self):
        self.second()
        before = self.tree(self.dir)
        library.add("Promo", "Change the title to {title}", (self.dir, self.key, 2))
        made = [library.use("Promo", {"title": t}, title=t, command="CMD") for t in ("Spring", "Winter")]
        self.assertNotEqual(*[os.path.dirname(m["video"]) for m in made])
        for m, t in zip(made, ("Spring", "Winter")):
            self.assertIn(f"Change the title to {t}\n", m["request"])
            self.assertIn("- longer title", m["request"])
            self.assertEqual(self.tree(os.path.dirname(m["video"])), before)
        self.assertEqual(self.tree(self.dir), before)
        with self.assertRaisesRegex(files.AppError, "no version 9"):
            library.add("Bad", "x", (self.dir, self.key, 9))

    def test_a_damaged_library_is_not_overwritten(self):
        p = os.path.join(files.data_dir(), "library.json")
        files.write_atomic(p, "{oops")
        with self.assertRaisesRegex(files.AppError, "can't be read"):
            library.add("A", "b")
        self.assertEqual(self.bytes(p), b"{oops")

    def test_setup_only_touches_its_own_section(self):
        mine = self.put("CLAUDE.md", "# My rules\r\nBe kind é\r\n".encode())
        self.assertEqual(len(setup.set_up(self.dir, "CMD")), 2)
        self.assertTrue(setup.is_set_up(self.dir))
        once = self.bytes(mine)
        self.assertTrue(once.startswith("# My rules\r\nBe kind é\r\n".encode()) and b"CMD guide" in once)
        self.assertEqual(setup.set_up(self.dir, "CMD"), [])
        setup.set_up(self.dir, "OTHER")
        self.assertEqual(self.bytes(mine).count(b"cutwillow:start"), 1)
        setup.set_up(self.dir, "CMD", remove=True)
        self.assertEqual(self.bytes(mine), "# My rules\r\nBe kind é\r\n".encode())
        self.assertFalse(os.path.exists(os.path.join(self.dir, "AGENTS.md")))


class Server(Base):
    def setUp(self):
        super().setUp()
        self.app = server.App()
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def ask(self, route, body=None, headers={}, **q):
        q.setdefault("t", self.app.token)
        r = urllib.request.Request(f"http://127.0.0.1:{self.app.port}{route}?" + urllib.parse.urlencode(q),
                                   data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=10) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_needs_the_secret_and_the_right_host(self):
        self.assertEqual(self.ask("/api/recent", t="wrong")[0], 403)
        self.assertEqual(self.ask("/api/recent", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.ask("/api/recent")[0], 200)
        self.assertIn(b"<title>Cutwillow", self.ask("/")[1])

    def test_an_older_running_copy_is_not_reused(self):
        p = os.path.join(files.data_dir(), "session.json")
        files.write_json(p, {"port": self.app.port, "token": self.app.token})
        self.assertTrue(server.running(p))
        with mock.patch.object(server, "VERSION", "99"):
            here = {"app": "Cutwillow", "version": "0.3.0"}
            with mock.patch("json.load", side_effect=[files.read_json(p), here]):
                self.assertIsNone(server.running(p))

    def test_the_helper_waits_for_a_window_that_sleeps(self):
        self.assertEqual(self.app.patience(), 180)
        self.ask("/api/ping", w="a")
        self.ask("/api/ping", w="b")
        self.ask("/api/bye", {}, w="a")
        self.assertGreater(self.app.patience(), 3600)      # b is still open, however quiet
        self.assertEqual(self.ask("/api/bye", {}, w="b", t="wrong")[0], 403)
        self.assertGreater(self.app.patience(), 3600)
        self.ask("/api/bye", {}, w="b")
        self.assertEqual(self.app.patience(), 180)
        self.ask("/api/ping", w="c")
        self.app.windows["c"] -= 13 * 3600      # lost without a goodbye
        self.assertEqual(self.app.patience(), 180)

    def test_ranges(self):
        v = self.video(data=b"0123456789")
        for ask, want in {"bytes=2-4": (206, b"234"), "bytes=-3": (206, b"789"), "bytes=-99": (206, b"0123456789"), "bytes=50-": (416, b"")}.items():
            self.assertEqual(self.ask("/media", path=v, headers={"Range": ask}), want)

    def test_a_new_video_is_kept_once_before_a_request(self):
        v = self.video("Rev 1.mp4")
        self.assertIsNone(json.loads(self.ask("/api/open", path=v)[1])["history"])
        for _ in range(2):
            d = json.loads(self.ask("/api/version/keep", {}, path=v)[1])
            self.assertEqual([(x["number"], x["summary"]) for x in d["history"]["versions"]], [(1, "Original")])
        w = self.video("Rev 2.mp4", b"two")
        d = json.loads(self.ask("/api/version/keep", {"into": "rev-1"}, path=w)[1])
        self.assertEqual((d["history"]["key"], d["history"]["current"]), ("rev-1", 2))

    def test_the_same_video_under_another_name(self):
        v = self.video("Talk.mp4", b"one")
        self.ask("/api/version/keep", {}, path=v)
        opened = lambda p: json.loads(self.ask("/api/open", path=p)[1])["sameAs"]
        self.assertIsNone(opened(v))
        with mock.patch.object(history, "_contents", side_effect=AssertionError("read in full")):
            self.assertIsNone(opened(self.video("Longer.mp4", b"another")))
            self.assertIsNone(opened(self.video("As long.mp4", b"two")))
        w = self.video("Talk copy.mp4", b"one")
        same = opened(w)
        self.assertEqual((same["title"], same["number"], same["video"]), ("Talk", 1, v))
        os.remove(v)
        self.assertEqual((opened(w)["name"], opened(w)["video"]), ("Talk.mp4", None))
        self.assertIsNone(json.loads(self.ask("/api/version/keep", {}, path=w)[1])["sameAs"])      # kept as a separate video

    def test_review_loop(self):
        v = self.video("Rev 1.mp4")
        self.assertEqual(self.ask("/api/version/save", {"new": True, "prompts": [""]}, path=v)[0], 200)
        d = json.loads(self.ask("/api/note/add", {"text": "fix", "seconds": 1}, path=v)[1])
        w = self.video("Rev 2.mp4", b"two")
        d = json.loads(self.ask("/api/version/save", {"video": "rev-1", "prompts": ["fix it"], "resolves": [d["notes"][0]["id"]]}, path=w)[1])
        self.assertEqual(d["history"]["current"], 2)
        self.assertEqual(self.ask("/version", path=w, key="rev-1", n=1), (200, b"one"))
        self.assertEqual(json.loads(self.ask("/api/open", path=v)[1])["notes"][0]["fixedIn"], 2)
        code, body = self.ask("/api/version/save", {"prompts": ["x"]}, path=w)
        self.assertEqual((code, "Nothing changed" in json.loads(body)["error"]), (400, True))

    def test_talk(self):
        self.assertEqual(json.loads(self.ask("/api/talk")[1]), {"ready": talk.ready()})
        with mock.patch.object(talk, "ready", lambda: False):
            code, said = self.ask("/api/talk", {"sound": ""})
            self.assertEqual((code, "Windows + H" in str(said)), (400, True))
        with mock.patch.object(talk, "ready", lambda: True), mock.patch.object(talk.subprocess, "run") as run:
            self.assertEqual(talk.write_down(bytes(64000)), "")      # silence never reaches the tool
            run.assert_not_called()
            loud = b"\x00\x10" * 32000
            run.return_value = mock.Mock(returncode=0, stdout=" [BLANK_AUDIO]\r\n Déplacez le titre.\n".encode())
            self.assertEqual(talk.write_down(loud), "Déplacez le titre.")
            run.return_value = mock.Mock(returncode=1, stdout=b"")
            for sound in (loud, b"\x00\x10" * talk.RATE * (talk.LONGEST + 1)):
                with self.assertRaises(AppError):
                    talk.write_down(sound)

    def test_tour_and_its_sample_film(self):
        self.assertEqual(json.loads(self.ask("/api/tour")[1]), {"seen": False, "shown": []})
        for name in ("captions", "captions", "news-0.6.0", "../x", ["a"]):
            self.ask("/api/tour", {"shown": name})
        self.assertEqual(json.loads(self.ask("/api/tour")[1]), {"seen": False, "shown": ["captions", "news-0.6.0"]})
        film = json.loads(self.ask("/api/tour", {})[1])["video"]
        d = json.loads(self.ask("/api/open", path=film)[1])
        self.assertEqual((d["sample"], d["history"]["current"], len(d["history"]["versions"])), (True, 3, 3))
        self.assertEqual([(n["version"], n["done"]) for n in d["history"]["notes"]], [(1, True), (1, True), (1, False)])
        self.assertEqual(json.loads(self.ask("/api/recent")[1]), [])      # the sample isn't one of your videos
        notes.add(film, "mine", 1)
        self.assertEqual(json.loads(self.ask("/api/tour", {})[1])["video"], film)
        self.assertEqual(notes.load(film)[0][0]["text"], "mine")      # seeing the tour again keeps what you did
        self.ask("/api/tour", {"done": True})
        self.assertTrue(json.loads(self.ask("/api/tour")[1])["seen"])

    def test_a_new_version_is_told_and_can_wait(self):
        self.assertEqual([update.number(x) for x in ("v0.10.0", "0.9.1", "v1.0.0-beta", "", None, 3)], [(0, 10, 0), (0, 9, 1), None, None, None, None])
        post = lambda b: json.loads(self.ask("/api/update", b)[1])
        with mock.patch.object(update, "VERSION", "0.9.0"):
            for tag in ("v0.9.0", "v0.8.9", "nightly", None):
                self.assertEqual(post({"found": tag}), {"new": None, "rest": False})
            self.assertEqual(post({"found": "v0.10.0"}), {"new": "0.10.0", "rest": False})
            post({"later": "0.10.0"})
            self.assertEqual(post({"found": "v0.10.0"}), {"new": "0.10.0", "rest": True})
            self.assertEqual(post({"found": "v0.11.0"}), {"new": "0.11.0", "rest": False})      # a newer one is news again
            with mock.patch.object(update.time, "time", return_value=time.time() + update.REST + 9):
                self.assertFalse(post({"found": "v0.10.0"})["rest"])

    def test_the_check_can_be_turned_off_and_keeps_other_choices(self):
        self.ask("/api/tour", {"done": True})
        self.assertTrue(json.loads(self.ask("/api/update")[1])["on"])
        self.assertFalse(json.loads(self.ask("/api/update", {"on": False})[1])["on"])
        self.assertFalse(json.loads(self.ask("/api/update")[1])["on"])
        self.assertTrue(json.loads(self.ask("/api/tour")[1])["seen"])

    def test_the_star_is_asked_for_once(self):
        self.assertTrue(json.loads(self.ask("/api/update")[1])["star"])
        with mock.patch.object(update.webbrowser, "open") as page:
            self.assertFalse(json.loads(self.ask("/api/update", {"star": False})[1])["star"])
            page.assert_not_called()
            self.ask("/api/update", {"star": True})
            page.assert_called_once_with(update.HOME)

    def test_downloading_opens_the_browser_and_lets_go_of_the_app(self):
        with mock.patch.object(update.webbrowser, "open") as page:
            self.assertEqual(json.loads(self.ask("/api/update", {"get": "app"})[1]), {"installer": False})      # run from the code
            page.assert_called_with(update.PAGE)
            self.assertEqual(self.app.patience(), 180)
            with mock.patch.object(update.sys, "frozen", True, create=True):
                self.ask("/api/update", {"get": "notes"})
                page.assert_called_with(update.PAGE)
                self.assertEqual(json.loads(self.ask("/api/update", {"get": "app"})[1]), {"installer": True})
            page.assert_called_with(update.INSTALLER)
        self.assertEqual(self.app.patience(), 10)      # with the window closed, the installer can replace its files

    def published(self, body=b"the new installer", tag="v99.0.0", digest=None, broken=False):
        """A stand-in for GitHub on this computer, and an updater that has finished downloading from it."""
        class Site(server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                d = json.dumps({"tag_name": tag, "assets": [{"name": "Cutwillow-Setup.exe", "size": len(body), "digest": digest or "sha256:" + hashlib.sha256(body).hexdigest()}]}).encode()
                data = d if self.path == "/latest" else body[:5] if broken else body
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        site = server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        with mock.patch.dict(os.environ, {"CUTWILLOW_TEST_UPDATE": str(site.server_address[1])}):
            self.ask("/api/update", {"now": "start"})
            return self.downloaded()

    def downloaded(self):
        end = time.time() + 10
        while (d := json.loads(self.ask("/api/update/progress")[1]))["stage"] == "downloading" and time.time() < end:
            time.sleep(0.02)
        return d

    def test_an_update_is_downloaded_only_when_asked_and_checked(self):
        self.ask("/api/update", {"found": "v99.0.0"})
        self.assertEqual(json.loads(self.ask("/api/update/progress")[1])["stage"], None)
        self.assertFalse(os.path.exists(update._folder()))
        d = self.published()
        self.assertEqual((d["stage"], d["version"], d["got"]), ("ready", "99.0.0", 17))
        self.assertEqual(files.stem(self.app.updater.path), "Cutwillow-Setup-99.0.0-1")
        self.assertEqual(json.loads(self.ask("/api/update", {"now": "stop"})[1])["stage"], None)

    def test_a_wrong_or_older_file_is_never_used(self):
        for how in ({"digest": "sha256:" + "0" * 64}, {"digest": "none"}, {"broken": True}, {"tag": "v0.0.1"}, {"tag": "nightly"}):
            d = self.published(**how)
            self.assertEqual((d["stage"], self.app.updater.path), ("failed", None), how)
            self.assertTrue(d["error"])
            with mock.patch.object(update, "_run") as run:
                self.assertEqual(self.ask("/api/update", {"now": "restart"})[0], 400)
                run.assert_not_called()
        with mock.patch.object(update, "_open", side_effect=OSError):
            self.ask("/api/update", {"now": "start"})
            self.assertIn("internet", self.downloaded()["error"])

    def test_an_update_waits_for_work_and_then_hands_over(self):
        self.published()
        go = lambda: self.ask("/api/update", {"now": "restart"}, w="mine")
        with mock.patch.object(update, "_run") as run:
            self.ask("/api/ping", w="other")
            self.assertIn(b"Another Cutwillow window", go()[1])
            self.ask("/api/bye", w="other")
            self.app.posts += 1      # a note being saved
            self.assertIn(b"still busy", go()[1])
            self.app.posts -= 1
            self.app.silences = mock.Mock(busy=True)      # a video being written
            self.assertIn(b"still busy", go()[1])
            self.app.silences = mock.Mock(busy=False)
            with mock.patch.object(update, "commands_running", return_value=True):
                self.assertIn(b"Your assistant", go()[1])
            run.assert_not_called()
            self.assertFalse(self.app.closing.is_set())
            self.assertEqual(go(), (200, b'{"closing": true}'))
            run.assert_called_once()
        self.assertTrue(self.app.stop.wait(2))
        self.assertEqual(self.ask("/api/update", {"star": False})[0], 400)      # nothing can be saved any more
        with mock.patch.object(update, "VERSION", "99.0.0"):
            back = update.resume()
        self.assertEqual((back["port"], back["token"], back["done"]), (self.app.port, self.app.token, True))
        self.assertIsNone(update.resume())      # once

    def test_an_installer_that_cannot_start_leaves_the_app_open(self):
        self.published()
        with mock.patch.object(update, "_run", side_effect=OSError):
            self.assertEqual(self.ask("/api/update", {"now": "restart"})[0], 400)
        self.assertEqual((self.app.updater.stage, self.app.closing.is_set(), self.app.stop.is_set(), update.resume()), ("failed", False, False, None))
        self.assertEqual(self.ask("/api/update", {"star": False})[0], 200)
        self.published()
        with open(self.app.updater.path, "ab") as f:
            f.write(b"!")
        with mock.patch.object(update, "_run") as run:
            self.assertIn(b"changed", self.ask("/api/update", {"now": "restart"})[1])
            run.assert_not_called()

    def test_the_window_may_only_reach_github_for_the_version(self):
        with urllib.request.urlopen(self.app.url()) as r:
            self.assertIn(f"connect-src 'self' {update.ASK};", r.headers["Content-Security-Policy"])

    def test_thumbnails_and_notes_of_earlier_versions(self):
        v = self.video("Rev 1.mp4")
        self.ask("/api/version/save", {"new": True}, path=v)
        n = json.loads(self.ask("/api/note/add", {"text": "fix", "seconds": 1}, path=v)[1])["notes"][0]
        w = self.video("Rev 2.mp4", b"two")
        d = json.loads(self.ask("/api/open", path=w)[1])
        self.assertEqual((d["history"], [x["id"] for x in d["histories"][0]["open"]]), (None, [n["id"]]))
        h = json.loads(self.ask("/api/version/save", {"video": "rev-1", "prompts": ["x"]}, path=w)[1])["history"]
        self.assertEqual([(x["live"], x["thumb"]) for x in h["versions"]], [(True, False)] * 2)
        self.assertEqual((h["notes"][0]["version"], h["origin"]), (1, None))
        self.assertEqual(self.ask("/thumb", path=w, key="rev-1", n=1)[0], 404)
        jpg = b"\xff\xd8small"
        self.assertEqual(self.ask("/api/version/thumb", {"key": "rev-1", "number": 1, "frame": base64.b64encode(jpg).decode()}, path=w)[0], 200)
        self.assertEqual(self.ask("/thumb", path=w, key="rev-1", n=1), (200, jpg))
        self.assertEqual(self.ask("/api/version/thumb", {"key": "rev-1", "number": 1, "frame": base64.b64encode(b"<html>").decode()}, path=w)[0], 400)
        h = json.loads(self.ask("/api/version/mark", {"key": "rev-1", "number": 1, "mark": "bad", "why": "dull"}, path=w)[1])["history"]
        self.assertEqual([(x["mark"], x["why"], x["undo"]) for x in h["versions"]], [("bad", "dull", []), (None, "", [])])
        os.remove(v)
        d = json.loads(self.ask("/api/note/update", {"id": n["id"], "done": True, "on": v}, path=w)[1])
        self.assertEqual((d["path"], d["history"]["notes"][0]["done"], d["history"]["versions"][0]["live"]), (w, True, False))
        self.assertEqual(self.ask("/api/note/delete", {"id": n["id"], "on": os.path.join(self.dir, "secret.txt")}, path=w)[0], 400)

    def test_project_fork_and_library_routes(self):
        files.write_atomic(os.path.join(self.dir, "make.py"), "one")
        v = self.video()
        self.assertEqual(json.loads(self.ask("/api/project", dir=self.dir)[1])["files"], 2)
        self.assertEqual(self.ask("/api/project", dir=os.path.expanduser("~"))[0], 400)
        d = json.loads(self.ask("/api/version/save", {"new": True, "project": self.dir}, path=v)[1])
        self.assertEqual((d["history"]["project"], d["history"]["versions"][0]["project"]["files"]), (self.dir, 2))
        f = json.loads(self.ask("/api/version/fork", {"key": "cut", "number": 1, "title": "Other"}, path=v)[1])
        self.assertEqual((f["history"]["key"], os.path.basename(f["folder"])), ("other", "Other"))
        self.assertEqual(self.ask("/api/library/add", {"name": "T", "text": "Do {x}", "from": [self.dir, "cut", 1]})[0], 200)
        x = json.loads(self.ask("/api/library")[1])[0]
        self.assertEqual(x["blanks"], ["x"])
        self.assertEqual(self.ask("/api/library/use", {"id": x["id"], "values": {}})[0], 400)
        self.assertTrue(os.path.isfile(json.loads(self.ask("/api/library/use", {"id": x["id"], "values": {"x": "y"}})[1])["video"]))
        self.assertEqual(self.ask("/api/library", t="wrong")[0], 403)

    def test_only_videos_and_stills_are_served(self):
        v = self.video()
        secret = os.path.join(self.dir, "secret.txt")
        files.write_atomic(secret, "x")
        self.assertEqual(self.ask("/media", path=secret)[0], 400)
        self.assertEqual(self.ask("/still", path=v, file="../secret.txt")[0], 404)

    def test_the_window_makes_and_chooses_sets(self):
        v = self.video()
        history.save(v, new=True)
        do = lambda what, **body: json.loads(self.ask("/api/rule/" + what, {"key": "cut", **body}, path=v)[1])
        do("add", kind="tell", text="Keep the mood calm")
        info = do("set/new", name="Short videos")
        [one] = info["ruleSets"]
        self.assertEqual((info["history"]["set"], one["name"], one["small"]), (one["id"], "Short videos", "1 of your own"))
        info = do("set/new", name="Lessons", copy=False)
        self.assertEqual((info["history"]["rules"], len(info["ruleSets"])), ([], 2))
        self.assertEqual(len(do("set/use", id=one["id"])["history"]["rules"]), 1)
        self.assertEqual(do("set/rename", id=one["id"], name="Shorts")["ruleSets"][0]["name"], "Shorts")
        self.assertEqual(len(do("set/remove", id=one["id"])["ruleSets"]), 1)
        self.assertTrue(do("pause", paused=True)["history"]["paused"])
        files.write_atomic(rules._sets_path(), "{")
        self.assertEqual(json.loads(self.ask("/api/open", path=v)[1])["ruleSets"], [])
        self.assertEqual(self.ask("/api/rule/set/new", {"key": "cut", "name": "More"}, path=v)[0], 400)

    def test_the_window_starts_and_stops_captions(self):
        v = self.video()
        self.assertEqual(json.loads(self.ask("/api/captions/better")[1])["have"], False)
        with mock.patch.object(captions, "write_down", return_value={"language": "en", "lines": []}):
            end = time.time() + 10
            while (r := json.loads(self.ask("/api/captions", path=v, language="en")[1]))["state"] == "working" and time.time() < end:
                time.sleep(0.02)
        self.assertEqual(r["state"], "done")
        with mock.patch.object(captions, "add", return_value=v) as add:
            self.ask("/api/captions/add", {"lines": [{"start": 0, "end": 1, "text": "a"}], "style": {"base": "box"}, "language": "en"}, path=v)
            while json.loads(self.ask("/api/captions/add", path=v)[1])["state"] == "working" and time.time() < end:
                time.sleep(0.02)
        self.assertEqual(add.call_args[0][2:4], ({"base": "box"}, "en"))
        look = json.loads(self.ask("/api/captions/styles")[1])
        self.assertEqual((len(look["styles"]), look["last"]["base"]), (6, "highlight"))
        self.assertEqual([self.ask(f"/fonts/{x}.ttf")[0] for x in look["fonts"]], [200] * len(look["fonts"]))


FILMS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cutwillow", "sample")

@unittest.skipUnless(files.tool("ffmpeg") and files.tool("ffprobe"), "ffmpeg is not installed")
class Check(Base):
    def film(self, n):
        return os.path.join(FILMS, f"{n}.mp4")

    def states(self, old, new, *changes):
        r = check.compare(old, new, [history.parse_change(c) for c in changes])
        return [c["state"] for c in r["changes"]], r["extra"]

    def test_true_changes_are_found(self):
        self.assertEqual(self.states(self.film(1), self.film(2), "0:00-0:03 bigger title", "0:09 cut 3s: slow part", "softer"), (["seen", "length", "none"], []))
        self.assertEqual(self.states(self.film(2), self.film(3), "0:00-0:11 warmer colors", "0:03-0:06 caption"), (["seen", "seen"], []))

    def test_a_made_up_change_and_a_change_left_out(self):
        states, extra = self.states(self.film(1), self.film(2), "0:05-0:07 new shot of the boat", "0:09 cut 3s: slow part")
        self.assertEqual((states, [(x["kind"], x["start"]) for x in extra]), (["unseen", "length"], [("picture", 0)]))
        self.assertLess(abs(extra[0]["end"] - 3), 0.6)

    def test_lengths(self):
        self.assertEqual(self.states(self.film(2), self.film(2), "0:09 cut 3s: slow part"), (["off"], []))
        states, extra = self.states(self.film(1), self.film(2), "0:00-0:03 bigger title")
        self.assertEqual((states, extra[0]["kind"], extra[0]["seconds"], len(extra)), (["seen"], "length", -3, 1))
        self.assertLess(abs(extra[0]["start"] - 9), 1.1)

    def make(self, name, *options):
        p = os.path.join(self.dir, name)
        subprocess.run([files.tool("ffmpeg"), "-v", "error", *options, "-t", "8", p], check=True)
        return p

    def test_a_change_inside_an_added_part_is_not_called_missing(self):
        states, _ = self.states(self.film(2), self.film(1), "0:09 added 3s: the slow part is back", "0:09.5-0:11 caption on it")
        self.assertEqual(states, ["length", "added"])

    def test_sound_counts_and_a_smaller_slower_copy_is_the_same_video(self):
        a = self.make("a.mp4", "-f", "lavfi", "-i", "testsrc=s=640x360:r=30", "-f", "lavfi", "-i", "sine=300:r=48000", "-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p")
        loud = self.make("loud.mp4", "-i", a, "-af", "volume=3:enable='between(t,2,5)'", "-c:v", "copy")
        self.assertEqual(self.states(a, loud, "0:02-0:05 voice louder", "0:06-0:07 voice louder"), (["seen", "unseen"], []))
        self.assertEqual([x["kind"] for x in self.states(a, loud)[1]], ["sound"])
        self.assertEqual(self.states(a, self.make("small.mp4", "-i", a, "-r", "24", "-s", "426x240", "-c:v", "mpeg4", "-q:v", "9")), ([], []))

    def test_a_small_change_such_as_a_price_is_found(self):
        def film(name, digit, size="960x540", place="300:200", more=(), background="testsrc2"):
            """A moving picture with a red badge, and a white digit of 24 by 40 on it. The strokes are 6 wide."""
            x, y = map(int, place.split(":"))
            boxes = [f"drawbox={x}:{y}:120:80:red:fill"]
            for strokes, when in digit:
                for sx, sy, w, h in strokes:
                    boxes.append(f"drawbox={x + 48 + sx}:{y + 20 + sy}:{w}:{h}:white:fill:enable='{when}'")
            return self.make(name, "-f", "lavfi", "-i", f"{background}=s={size}:r=30", "-vf", ",".join(boxes + list(more)), "-c:v", "mpeg4", "-q:v", "4")
        four = [(0, 0, 6, 20), (0, 18, 24, 6), (18, 0, 6, 40)]
        nine = [*four, (0, 0, 24, 6), (0, 34, 24, 6)]
        for shape in ("960x540", "540x960"):
            old = film(f"old-{shape}.mp4", [(four, "1")], shape)
            new = film(f"new-{shape}.mp4", [(four, "lt(t,5)"), (nine, "gte(t,5)")], shape)
            with self.subTest(shape=shape):
                extra = self.states(old, new)[1]
                self.assertEqual([x["kind"] for x in extra], ["picture"])
                self.assertLess(abs(extra[0]["start"] - 5) + abs(extra[0]["end"] - 8), 1)
                self.assertEqual(self.states(old, new, "0:05-0:08 new price", "0:01-0:03 new price"), (["seen", "unseen"], []))
                self.assertEqual(self.states(new, self.make(f"copy-{shape}.mp4", "-i", new, "-r", "24", "-vf", "scale=iw/2:-2", "-c:v", "mpeg4", "-q:v", "8")), ([], []))
        # The price changes at the right moment in both, so taking out a second before it isn't another change.
        cut = self.make("cut.mp4", "-i", new, "-vf", "select='not(between(t,2,2.98))',setpts=N/30/TB", "-c:v", "mpeg4", "-q:v", "4")
        self.assertEqual(self.states(new, cut, "0:02 cut 1s: pause"), (["length"], []))

    def test_a_change_beside_a_missing_one_is_not_proof_of_it(self):
        a = self.make("a.mp4", "-f", "lavfi", "-i", "color=gray:s=320x180:r=24", "-c:v", "mpeg4")

        def boxed(name, when):
            return self.make(name, "-i", a, "-vf", f"drawbox=40:40:90:60:white:fill:enable='{when}'", "-c:v", "mpeg4", "-q:v", "2")
        first, last = boxed("first.mp4", "between(t,0,4)"), boxed("last.mp4", "gte(t,4)")
        both = boxed("both.mp4", "between(t,0,4)+between(t,5,7)")
        short = boxed("short.mp4", "between(t,1,4.6)")
        for film, changes, want in (
                (first, ("0:00-0:04 bigger title", "0:04-0:07 light on the boat"), ["seen", "unseen"]),
                (first, ("0:04-0:07 light on the boat", "0:00-0:04 bigger title"), ["unseen", "seen"]),      # listed in any order
                (first, ("0:00-0:04 bigger title", "0:04 light on the boat"), ["seen", "unseen"]),
                (first, ("0:00 bigger title", "0:04-0:07 light on the boat"), ["seen", "unseen"]),
                (first, ("0:00-0:03 bigger title", "0:04-0:07 light on the boat"), ["seen", "unseen"]),      # the title stayed a second too long
                (last, ("0:00-0:04 bigger title", "0:04-0:08 light on the boat"), ["unseen", "seen"]),
                (last, ("0:01-0:04 bigger title", "0:04 light on the boat"), ["unseen", "seen"]),
                (both, ("0:00-0:04 bigger title", "0:04-0:07 light on the boat"), ["seen", "seen"]),
                (short, ("0:01-0:04 bigger title", "0:04 light on the boat"), ["seen", "seen"]),
                (last, ("0:04 light on the boat", "0:05 bird"), ["seen", "seen"])):
            with self.subTest(film=os.path.basename(film), changes=changes):
                self.assertEqual(self.states(a, film, *changes)[0], want)

    def test_the_answer_is_kept_and_reaches_the_window_and_the_assistant(self):
        v = os.path.join(self.dir, "Film 2.mp4")
        shutil.copy(self.film(1), os.path.join(self.dir, "Film.mp4"))
        shutil.copy(self.film(2), v)
        history.save(os.path.join(self.dir, "Film.mp4"), new=True)
        history.save(v, video="film", prompts=["x"], changes=["0:05-0:07 new shot"])
        q = check.Queue()
        self.assertEqual(q.ask(self.dir, "film", 1), {"state": "none"})
        self.assertEqual(q.ask(self.dir, "film", 2), {"state": "working"})
        end = time.time() + 60
        while (r := q.ask(self.dir, "film", 2))["state"] == "working" and time.time() < end:
            time.sleep(0.1)
        self.assertEqual((r["state"], r["against"], r["changes"]), ("done", 1, [{"state": "unseen"}]))
        with mock.patch.object(check, "compare", side_effect=AssertionError("compared twice")), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["check", self.dir, "film"]), 0)
        self.assertIn("NO CHANGE FOUND: 0:05-0:07 new shot", out.getvalue())
        self.assertEqual(history.verify(self.dir), [])

    def test_what_cannot_be_compared_says_so(self):
        a, b = self.video("Rev 1.mp4"), self.video("Rev 2.mp4", b"two")
        history.save(a, new=True)
        history.save(b, video="rev-1", prompts=["x"])
        with self.assertRaisesRegex(AppError, "can't be read"):
            check.check(self.dir, "rev-1", 2)
        with self.assertRaisesRegex(AppError, "no earlier version"):
            check.check(self.dir, "rev-1", 1)
        history.restore(self.dir, "rev-1", 1)
        self.assertEqual(check.Queue().ask(self.dir, "rev-1", 3), {"state": "none"})      # the same video again
        with mock.patch.object(check, "tool", return_value=None):
            self.assertEqual(check.Queue().ask(self.dir, "rev-1", 2), {"state": "none"})


@unittest.skipUnless(files.tool("ffmpeg") and files.tool("ffprobe"), "ffmpeg is not installed")
class Silences(Base):
    def film(self, beeps, length=8, name="Talk.mp4", noise=0.0, video="testsrc=s=320x180:r=25"):
        """A film with a tone at these moments, and the sound of a room between them."""
        path = os.path.join(self.dir, name)
        tone = beeps if isinstance(beeps, str) else "+".join(f"between(t,{a},{b})" for a, b in beeps) or "0"
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", video, "-f", "lavfi", "-i", f"aevalsrc='0.3*sin(2*PI*440*t)*({tone})+{noise}*(random(0)*2-1)':s=48000",
                        "-t", str(length), "-c:v", "mpeg4", "-q:v", "3", "-c:a", "aac", path], check=True)
        return path

    def near(self, got, want, by=0.07):
        self.assertEqual(len(got), len(want), got)
        for g, w in zip(got, want):
            for x, y in zip(g, w):
                self.assertAlmostEqual(x, y, delta=by)

    def test_pauses_are_found_in_a_quiet_and_in_a_noisy_room(self):
        for noise in (0, 0.03):
            r = silence.find(self.film([(1, 2), (2.3, 3), (5, 7)], noise=noise))
            self.near(r["pauses"], [(0, 1), (3, 5), (7, 8)])      # 0.3 seconds is part of talking
            self.assertEqual(max(r["wave"]), 1)

    def test_nothing_to_find_says_why(self):
        self.assertEqual(silence.find(self.film([(0, 8)]))["pauses"], [])
        self.assertEqual(silence.find(self.film([], noise=0.03))["pauses"], [])      # only a steady noise
        self.assertIn("silent", silence.find(self.film([]))["why"])
        mute = os.path.join(self.dir, "mute.mp4")
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=1", "-c:v", "mpeg4", mute], check=True)
        self.assertIn("no sound", silence.find(mute)["why"])
        with self.assertRaises(AppError):
            silence.find(self.video("broken.mp4"))

    def test_a_cut_is_a_new_version_and_the_original_stays(self):
        v = self.film([(1, 3), (5, 7)])
        before = self.bytes(v)
        history.save(v, new=True)
        notes.add(v, "here", 6)
        made = silence.cut(v, [[0, 0.75], [3.3, 4.7]], longer=1)
        self.assertEqual((self.bytes(v), os.path.basename(made)), (before, "Talk - no silences.mp4"))
        self.assertAlmostEqual(files.probe(made)["duration"], 8 - 2.15, delta=0.1)
        self.near(silence.find(made)["pauses"], [(2.25, 2.85), (4.85, 5.85)])      # sound is where it should be
        last = history.versions(self.dir, "talk")[-1]
        self.assertEqual((last["number"], last["prompts"], last["summary"]), (2, ["Cut the silences longer than 1 second"], "Silences cut"))
        self.assertAlmostEqual(sum(e["shift"] for e in last["edits"]), -2.15, delta=0.05)
        self.assertEqual([x[:2] for x in history.taken_out(made)], [(2, 1)])
        self.assertEqual(check.Queue().ask(self.dir, "talk", 2), {"state": "none"})      # our own work is not checked as an assistant's
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["notes", made])
        self.assertIn("V2 is V1 with silences cut by Cutwillow", out.getvalue())
        again = silence.cut(made, [[4.9, 5.7]])
        self.assertEqual(os.path.basename(again), "Talk - no silences 2.mp4")
        self.assertEqual([x[:2] for x in history.taken_out(again)], [(2, 1), (3, 2)])
        with open(again, "ab") as f:
            f.write(b"by an assistant")
        history.save(again, prompts=["brighter"])
        self.assertEqual(history.taken_out(again), [])

    def test_the_original_is_kept_first(self):
        other = self.video("Other.mp4")
        history.save(other, new=True)
        v = self.film([(1, 3), (5, 7)])
        before = self.bytes(v)
        made = silence.cut(v, [[3.2, 4.8]])      # never saved: a video of its own, although another one has versions here
        h = history.lookup(made)
        self.assertEqual((h["key"], h["current"], [x["file"] for x in h["versions"]]), ("talk", 2, ["Talk.mp4", "Talk - no silences.mp4"]))
        self.assertEqual([x["summary"] for x in h["versions"]], ["Original", "Silences cut"])
        self.assertEqual(self.bytes(history.object_path(self.dir, h["versions"][0]["sha256"])), before)
        self.film([(1, 2), (5, 7)], name=os.path.basename(made))      # changed since it was saved
        self.assertEqual(history.lookup(silence.cut(made, [[3, 4.8]]))["current"], 4)
        w = self.film([(1, 3), (5, 7)], name="Other 2.mp4")
        self.assertEqual(history.lookup(silence.cut(w, [[3, 4.8]], into="other"))["current"], 3)

    def test_picture_and_sound_stay_together_after_many_cuts(self):
        flash = "color=black:s=160x90:r=30,drawbox=c=white:t=fill:enable='gte(mod(t,0.5),0.25)'"
        v = self.film("gte(mod(t,0.5),0.25)", 60, video=flash)
        history.save(v, new=True)
        with mock.patch.object(silence, "_graph", wraps=silence._graph) as graph:
            made = silence.cut(v, [[i / 2 + 0.05, i / 2 + 0.2] for i in range(120)])
        self.assertEqual(graph.call_count, 1)
        raw = lambda *a: subprocess.run([files.tool("ffmpeg"), "-v", "error", "-i", made, *a, "-"], capture_output=True, check=True).stdout
        light = raw("-vf", "fps=100,scale=1:1,format=gray", "-f", "rawvideo")
        loud = raw("-ac", "1", "-ar", "8000", "-f", "u8")
        loud = [max(abs(x - 128) for x in loud[i:i + 80]) for i in range(0, len(loud) - 80, 80)]      # both 100 times a second now
        flashes = [i for i in range(1, len(light)) if light[i - 1] < 128 <= light[i]]
        tones = [i for i in range(3, len(loud)) if max(loud[i - 3:i]) < 15 <= loud[i]]
        self.assertEqual((len(flashes), len(tones)), (120, 120))
        self.assertLess(max(abs(x - y) for x, y in zip(flashes, tones)), 6)      # hundredths of a second

    def test_a_very_long_list_of_cuts_fits(self):
        v = self.film([(0, 30)], 30, video="testsrc=s=64x64:r=30")
        history.save(v, new=True)
        cuts = [[i / 50 + 0.02, i / 50 + 0.13] for i in range(0, 1480, 8)]
        with mock.patch.object(silence, "LONG", 1000):
            if subprocess.run([files.tool("ffmpeg"), "-v", "error", "-/version", "x"], capture_output=True).stderr.startswith(b"Unrecognized"):
                self.skipTest("this FFmpeg can't read long lists from a file")
            made = files.probe(silence.cut(v, cuts))["duration"]
            self.assertAlmostEqual(made, 30 + sum(e["shift"] for e in history.versions(self.dir, "talk")[-1]["edits"]), delta=0.1)

    def test_what_cannot_be_cut_changes_nothing(self):
        v = self.film([(1, 3), (5, 7)])
        for bad in ([], [[0, 8]]):
            with self.assertRaises(AppError):
                silence.cut(v, bad)
        self.assertEqual(history.videos(self.dir), [])
        history.save(v, new=True)
        for cuts, why in (([], "at least one"), ([[0, 8]], "Almost nothing"), ([[float("nan"), 2]], "can't be read")):
            with self.assertRaisesRegex(AppError, why):
                silence.cut(v, cuts)
        seen = sorted(os.listdir(self.dir))
        stopped = silence.Job()
        stopped.stop = True
        with self.assertRaises(silence.Stopped):
            silence.cut(v, [[3, 5]], job=stopped)
        with mock.patch.object(silence, "ENCODERS", (("nonsense",),)), self.assertRaises(AppError):
            silence.cut(v, [[3, 5]])

        def newer(*a):      # someone saves another version while this one is being written
            silence_write(*a)
            history.save(self.video("Talk 2.mp4"), prompts=["x"], video="talk")
        silence_write = silence.write
        with mock.patch.object(silence, "write", newer), self.assertRaisesRegex(AppError, "newer version"):
            silence.cut(v, [[3, 5]])
        self.assertEqual(sorted(os.listdir(self.dir)), sorted([*seen, "Talk 2.mp4"]))
        self.assertEqual([f for f in os.listdir(os.path.join(self.dir, history.DIR)) if "cutting" in f], [])

    def test_phone_videos_and_odd_sizes(self):
        v = self.film([(1, 3), (5, 7)], name="a.mp4", video="testsrc=s=322x182:r=30")
        turned = os.path.join(self.dir, "Phone.mov")
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-display_rotation", "90", "-i", v, "-c", "copy", turned], check=True)
        history.save(turned, new=True)
        made = files.probe(silence.cut(turned, [[3, 5]]))
        self.assertEqual((made["width"], made["height"]), (182, 322))

    def test_the_window_asks_and_waits(self):
        v = self.film([(1, 3), (5, 7)])
        history.save(v, new=True)
        desk, end = silence.Desk(), time.time() + 60
        while (r := desk.listen(v))["state"] == "working" and time.time() < end:
            time.sleep(0.05)
        self.near(r["pauses"], [(0, 1), (3, 5), (7, 8)])
        self.assertEqual(desk.progress(v), {"state": "none"})
        desk.start(v, [[3, 5]], 1)
        with self.assertRaisesRegex(AppError, "already"):
            desk.start(v, [[3, 5]], 1)
        self.assertTrue(desk.busy)
        while (r := desk.progress(v))["state"] == "working" and time.time() < end:
            time.sleep(0.05)
        self.assertEqual((r["state"], os.path.isfile(r["video"]), desk.busy), ("done", True, False), r)


@unittest.skipUnless(files.tool("ffmpeg") and files.tool("ffprobe"), "ffmpeg is not installed")
class Captions(Base):
    LINES = [{"start": 1, "end": 3, "text": "We left the harbour"}, {"start": 5, "end": 7, "text": "before sunset."}]

    def film(self, name="Talk.mp4", size="320x180", length=8):
        path = os.path.join(self.dir, name)
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", f"color=navy:s={size}:r=25", "-f", "lavfi", "-i", "aevalsrc='0.3*sin(2*PI*330*t)*(between(t,1,3)+between(t,5,7))':s=48000",
                        "-t", str(length), "-c:v", "mpeg4", "-q:v", "2", "-c:a", "aac", path], check=True)
        return path

    def light(self, video, at, part):
        """The brightest spot in a part of the picture: top or bottom."""
        return max(subprocess.run([files.tool("ffmpeg"), "-v", "error", "-ss", str(at), "-i", video, "-frames:v", "1", "-vf", f"crop=iw:ih/3:0:{'0' if part == 'top' else 'ih*2/3'},format=gray", "-f", "rawvideo", "-"],
                                  capture_output=True, check=True).stdout)

    def whisper(self, said):
        """A stand-in for the speech tool: one answer for each sound."""
        def run(names, language, job, step, better=False):
            for name in names:
                words = said.pop(0) if said else []
                files.write_json(name + ".json", {"result": {"language": "en" if language == "auto" else language}, "transcription": [{"tokens": [{"text": " " + w, "t_dtw": 20 + 30 * i, "p": p} for i, (w, p) in enumerate(words)]}]})
        return mock.patch.object(captions, "_whisper", run)

    def test_the_words_are_written_down_where_the_talking_is(self):
        v = self.film()
        first = [("Nobody", 0.9), ("said", 0.3), ("much.", 0.9)]
        with mock.patch.object(captions, "ready", return_value=True), self.whisper([first, first, [("The", 0.9), ("end.", 0.9)]]):
            r = captions.write_down(v, "en")
            self.assertEqual((r["language"], r["lines"][0]["text"], r["lines"][0]["unsure"]), ("en", "Nobody said much.", [1]))
            self.assertAlmostEqual(r["lines"][0]["start"], 1, delta=0.15)
        with mock.patch.object(captions, "ready", return_value=True), self.whisper([]):
            self.assertIn("No words", captions.write_down(v, "en")["why"])
            with self.assertRaisesRegex(AppError, "that language"):
                captions.write_down(v, "xx")

    def test_a_word_starts_where_the_one_before_it_ends(self):
        name = os.path.join(self.dir, "a.json")
        said = [(" We", 50), (" left", 80), (",", 82), (" the", 100), (" har", 130), ("bour", 160), (" now", 400)]      # where each part ends
        files.write_json(name, {"result": {"language": "en"}, "transcription": [{"tokens": [{"text": t, "t_dtw": end, "p": 0.9} for t, end in said]}]})
        words = captions._read(name)[1]
        self.assertEqual([w[0] for w in words], ["We", "left,", "the", "harbour", "now"])
        for w, (start, end) in zip(words, [(0.28, 0.5), (0.5, 0.8), (0.8, 1.0), (1.13, 1.6), (3.73, 4.0)]):      # "now" comes after a pause
            self.assertAlmostEqual(w[1], start, delta=0.01, msg=w)
            self.assertAlmostEqual(w[3], end, delta=0.01, msg=w)
        placed = captions._place([[t, a, p, b] for t, a, p, b in words], [[0.2, 1.7], [3.6, 4.2]])
        self.assertEqual([w[4] for w in placed], [0, 0, 0, 0, 1])
        self.assertEqual((placed[0][1], placed[3][2], placed[4][1]), (0.2, 1.7, 3.6))

    def test_long_sentences_are_divided_into_even_lines(self):
        said = "The water was so still, that you could hear the oars of the other boats far away on the lake".split()
        words = [[w, 1 + i * 0.3, 1.3 + i * 0.3, 0.9] for i, w in enumerate(said)]
        lines = captions._lines(words, captions.WIDE)
        self.assertEqual(" ".join(x["text"] for x in lines), " ".join(said))
        self.assertTrue(all(len(x["text"]) <= captions.WIDE and len(x["text"].split()) > 1 for x in lines), lines)
        self.assertTrue(all(a["end"] <= b["start"] + 0.001 for a, b in zip(lines, lines[1:])), lines)
        self.assertEqual(lines[0]["text"], "The water was so still,")

    def test_lines_from_the_window_are_put_right(self):
        got = captions.check_lines([{"start": 5, "end": 99, "text": " b \n c "}, {"start": 1, "end": 6, "text": "a"}, {"start": 2, "end": 3, "text": "  "}, {"start": 50, "end": 51, "text": "late"}], 8)
        self.assertEqual(got, [{"start": 1, "end": 5, "text": "a", "times": [[1, 5]]}, {"start": 5, "end": 8, "text": "b c", "times": [[5, 6.5], [6.5, 8]]}])
        kept = captions.check_lines([{"start": 1, "end": 3, "text": "a b", "times": [[0, 2], [1.5, 9]], "rows": [1, 1]}, {"start": 4, "end": 5, "text": "a b", "times": [[4, float("nan")], [4, 5]], "rows": [3]}], 8)
        self.assertEqual(kept[0], {"start": 1, "end": 3, "text": "a b", "times": [[1, 2], [1.5, 3]], "rows": [1, 1]})
        self.assertEqual(kept[1], {"start": 4, "end": 5, "text": "a b", "times": [[4, 4.5], [4.5, 5]]})
        with self.assertRaises(AppError):
            captions.check_lines([{"start": 1, "end": 2, "text": " "}], 8)
        self.assertEqual(captions.srt(got[:1]), "1\n00:00:01,000 --> 00:00:05,000\na\n\n")

    def test_every_style_can_be_written(self):
        for text, other in (("We left {the} harbour", "montserrat"), ("غادرنا الميناء قبل الغروب", "cairo")):
            lines = captions.check_lines([{"start": 1, "end": 3, "text": text}], 8)
            for base in styles.STYLES:
                for move in styles.MOVES:
                    font, out = styles.ass(lines, 320, 180, styles.clean({"base": base, "move": move, "font": "montserrat"}))
                    self.assertEqual(font, other)
                    self.assertTrue(os.path.isfile(styles.font_file(font)) and os.path.isfile(os.path.join(styles.HERE, font + ".txt")))
                    self.assertEqual(out.count("Dialogue:"), 4 if base == "one" else 2 if base in ("calm", "box") else 1)
                    self.assertEqual("\\{" in out, other == "montserrat")
        arabic = [{"text": "غادرنا"}]
        self.assertEqual([styles.font_for({"base": b, "font": "notonastaliqurdu"}, arabic) for b in ("plain", "box", "calm")], ["notonastaliqurdu", "cairo", "cairo"])
        self.assertEqual(styles.rows_of("We left the harbour before".split(), 14), [3, 2])
        self.assertIn("İYİ", styles.ass(captions.check_lines([{"start": 1, "end": 3, "text": "iyi"}], 8), 320, 180, styles.clean({"base": "one"}), "tr")[1])
        long = styles.ass(captions.check_lines([{"start": 1, "end": 3, "text": "a" * 60}], 8), 180, 320, styles.clean({}))[1]
        self.assertIn("\\fs", long)      # smaller, so that it fits

    def test_a_style_has_only_what_is_known(self):
        self.assertEqual(styles.clean(None), styles.clean({"base": "x", "font": "../x", "color": "red", "move": "x", "size": ["small"]}))
        mine = {"base": "box", "font": "caveat", "color": "#111111", "accent": "#a9d46f", "move": "slide", "size": "large", "place": "middle"}
        self.assertEqual(styles.clean({**mine, "more": 1}), mine)
        styles.remember(mine)
        self.assertEqual(styles.table()["last"], mine)

    def test_captions_are_a_new_version_and_can_be_corrected(self):
        v = self.film()
        before = self.bytes(v)
        made = captions.add(v, self.LINES, {"base": "plain", "size": "large"}, "en")
        h = history.lookup(made)
        self.assertEqual((self.bytes(v), os.path.basename(made), [x["summary"] for x in h["versions"]]), (before, "Talk - captions.mp4", ["Original", "Captions added"]))
        self.assertAlmostEqual(files.probe(made)["duration"], 8, delta=0.1)
        self.assertGreater(self.light(made, 2, "bottom"), 180)
        self.assertLess(self.light(made, 2, "top"), 100)
        self.assertLess(self.light(made, 4, "bottom"), 100)
        self.assertEqual(history.captioned(made), {"number": 2, "under": 1, "exact": True})
        self.assertEqual(check.Queue().ask(self.dir, "talk", 2), {"state": "none"})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["notes", made])
            cli.main(["captions", made])
        self.assertIn("V2 is V1 with captions put on by Cutwillow", out.getvalue())
        self.assertIn("We left the harbour", out.getvalue())
        again = captions.add(made, [{"start": 1, "end": 3, "text": "Hello"}], {"base": "calm", "place": "top"}, "en")
        last = history.versions(self.dir, "talk")[-1]
        self.assertEqual((last["number"], last["summary"], last["captions"]["under"], last["captions"]["style"]["place"]), (3, "Captions corrected", 1, "top"))
        self.assertGreater(self.light(again, 2, "top"), 180)
        self.assertLess(self.light(again, 2, "bottom"), 100)      # the first ones are gone
        self.assertEqual([x[:2] for x in history.taken_out(again)], [(3, 1)])
        cut = silence.cut(again, [[3.3, 4.7]])
        self.assertEqual([x[:2] for x in history.taken_out(cut)], [(3, 1), (4, 3)])
        self.assertEqual(history.captioned(cut), {"number": 3, "under": 1, "exact": False})
        with self.assertRaisesRegex(AppError, "already has the captions"):
            captions.add(cut, self.LINES)

    def test_an_older_version_gets_captions_in_one_step(self):
        v, home = self.film(), os.path.join(self.dir, "project")
        os.mkdir(home)
        files.write_json(os.path.join(home, "cut.json"), 1)
        history.save(v, new=True, project=home)
        files.write_json(os.path.join(home, "cut.json"), 2)
        for n in (2, 3):
            history.save(self.film(f"{n}.mp4", length=8 + n), video="talk", prompts=["go on"])
        made = captions.add(v, self.LINES)
        h = history.lookup(made)
        new = h["versions"][-1]
        self.assertEqual((new["number"], new["base"], new["captions"]["under"], history.chain(h["versions"], 4)), (4, 1, 1, [4, 1]))
        self.assertEqual([x[:2] for x in history.taken_out(made)], [(4, 1)])
        self.assertEqual(files.read_json(os.path.join(home, "cut.json")), 2)      # the project folder belongs to the newest
        self.assertEqual([f["sha256"] for f in history.project_files(self.dir, new)], [f["sha256"] for f in history.project_files(self.dir, h["versions"][0])])
        cut = silence.cut(v, [[3.3, 4.7]])
        self.assertEqual(history.chain(history.lookup(cut)["versions"], 5), [5, 1])
        again = captions.add(made, self.LINES, {"base": "one"})      # corrected, although V5 is newer
        last = history.versions(self.dir, "talk")[-1]
        self.assertEqual((last["number"], last["base"], last["captions"]["under"], history.captioned(again)["exact"]), (6, 4, 1, True))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["notes", made])
        self.assertIn("V4 was made from V1", out.getvalue())

    def test_what_goes_wrong_leaves_nothing_behind(self):
        v = self.film()
        history.save(v, new=True)
        seen, stopped = sorted(os.listdir(self.dir)), silence.Job()
        stopped.stop = True
        with self.assertRaises(silence.Stopped):
            captions.add(v, self.LINES, job=stopped)
        with self.assertRaises(AppError):
            captions.add(v, [])
        self.assertEqual(sorted(os.listdir(self.dir)), seen)
        self.assertEqual([f for f in os.listdir(os.path.join(self.dir, history.DIR)) if "captions" in f], [])

    def test_a_subtitle_file_never_replaces_another(self):
        v = self.film()
        self.assertEqual([os.path.basename(captions.save_file(v, self.LINES)) for _ in range(2)], ["Talk.srt", "Talk 2.srt"])
        self.assertIn(b"00:00:05,000 --> 00:00:07,000\r\nbefore sunset.", self.bytes(os.path.join(self.dir, "Talk.srt")))

    def test_the_download_is_only_kept_when_it_is_the_right_file(self):
        big = self.video("big", b"x" * 300_000)
        address = "file:" + urllib.request.pathname2url(big) if sys.platform == "win32" else "file://" + urllib.request.pathname2url(big)

        def fetch(sha):
            with mock.patch.object(captions, "BETTER", (address, 300_000, sha)):
                b, end = captions.Better(), time.time() + 20
                self.assertFalse(captions.has_better())
                b.start()
                while b.look()["stage"] == "downloading" and time.time() < end:
                    time.sleep(0.02)
                return b.look()
        self.assertEqual(fetch("0" * 64)["stage"], "failed")
        self.assertEqual(os.listdir(os.path.dirname(captions.better_path())), [])
        r = fetch(hashlib.sha256(b"x" * 300_000).hexdigest())
        self.assertEqual((r["have"], r["stage"], r["why"]), (True, None, None))

    def test_the_window_asks_and_waits(self):
        v = self.film()
        desk, end = captions.Desk(), time.time() + 60
        with mock.patch.object(captions, "write_down", return_value={"language": "en", "lines": self.LINES}):
            while (r := desk.listen(v))["state"] == "working" and time.time() < end:
                time.sleep(0.02)
        self.assertEqual((r["state"], r["lines"]), ("done", self.LINES))
        desk.start(v, self.LINES, {"place": "top"}, "en")
        with self.assertRaisesRegex(AppError, "already"):
            desk.start(v, self.LINES)
        while (r := desk.progress(v))["state"] == "working" and time.time() < end:
            time.sleep(0.05)
        self.assertEqual((r["state"], os.path.isfile(r["video"]), desk.busy), ("done", True, False), r)


@unittest.skipUnless(files.tool("ffmpeg") and files.tool("ffprobe"), "ffmpeg is not installed")
class Rules(Base):
    BOX = [0.74, 0.8, 0.22, 0.14]

    def film(self, name, logo="1", length=8, more="null", sound="0.3*sin(2*PI*440*t)"):
        """A moving picture with a small drawn logo, which shows while `logo` is true."""
        path = os.path.join(self.dir, name)
        mark = ",".join(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={c}:t=fill:enable='{logo}'" for x, y, w, h, c in
                        ((480, 292, 130, 44, "white"), (488, 300, 30, 28, "navy"), (528, 300, 8, 28, "navy"), (546, 300, 50, 8, "navy"), (546, 320, 34, 8, "navy")))
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=25:start_scale=2:end_scale=0.2:end_pts=200", "-f", "lavfi", "-i", f"aevalsrc='{sound}':s=48000",
                        "-t", str(length), "-vf", f"{mark},{more}", "-c:v", "mpeg4", "-q:v", "3", "-c:a", "aac", path], check=True)
        return path

    def saved(self, *films):
        for i, f in enumerate(films):
            history.save(f, prompts=["go on"], **({"video": "film"} if i else {"new": True, "title": "Film"}))

    def test_a_missing_or_moved_logo_is_found(self):
        self.saved(self.film("1.mp4"), self.film("2.mp4", more="hue=h=90"), self.film("3.mp4", logo="not(between(t,3,5))"), self.film("4.mp4", more="hflip"))
        r = rules.add(self.dir, "film", "logo", 1, box=self.BOX, at=2)
        found = [rules.check(self.dir, "film", n)[r["id"]] for n in (1, 2, 3, 4)]
        self.assertEqual([x["state"] for x in found], ["kept", "kept", "broken", "broken"])
        [gap] = found[2]["places"]
        self.assertAlmostEqual(gap["start"], 3, delta=0.3)
        self.assertAlmostEqual(gap["end"], 5, delta=0.3)
        self.assertEqual(found[3]["places"], [{"start": 0, "end": 8}])
        self.assertEqual(rules.broken(self.dir, "film", 3), [f"Your logo wasn't seen (from {files.clock(gap['start'])} to {files.clock(gap['end'])})"])
        with mock.patch.object(rules, "_looks", side_effect=AssertionError("looked twice")):
            rules.check(self.dir, "film", 3)

    def test_a_logo_that_starts_later_is_only_expected_from_there(self):
        self.saved(self.film("1.mp4", logo="gt(t,1.9)"), self.film("2.mp4", logo="gt(t,1.9)*lt(t,6)"))
        r = rules.add(self.dir, "film", "logo", 1, box=self.BOX, at=4)
        self.assertEqual(rules.check(self.dir, "film", 2)[r["id"]]["state"], "broken")
        self.assertEqual(rules.check(self.dir, "film", 1)[r["id"]]["state"], "kept")
        self.assertIn("from 2 seconds after the start", rules.shown(self.dir, "film")["rules"][0]["ask"])

    def test_the_ending_stays_the_same_wherever_it_is(self):
        one = self.film("1.mp4")
        def made(name, *how):
            path = os.path.join(self.dir, name)
            subprocess.run([files.tool("ffmpeg"), "-v", "error", "-nostdin", "-y", *how, "-c:v", "mpeg4", "-q:v", "4", "-c:a", "aac", path], check=True)
            return path
        self.saved(one, made("2.mp4", "-ss", "2", "-i", one), made("3.mp4", "-i", one, "-vf", "drawbox=x=40:y=40:w=200:h=60:color=white:t=fill:enable='gt(t,6)'"),
                   made("4.mp4", "-i", one, "-af", "volume=0:enable='gt(t,5.5)'"), made("5.mp4", "-i", one, "-t", "7"), made("6.mp4", "-i", one, "-vf", "hue=s=0:enable='lt(t,3)'"))
        r = rules.add(self.dir, "film", "ending", 1, seconds=3)
        found = {n: rules.check(self.dir, "film", n)[r["id"]] for n in range(1, 7)}
        self.assertEqual([x["state"] for x in found.values()], ["kept", "kept", "broken", "broken", "broken", "kept"])
        self.assertAlmostEqual(found[3]["places"][0]["start"], 6, delta=0.5)
        self.assertEqual(found[4]["places"][0]["kind"], "sound")
        rules.keep_ending(self.dir, "film", r["id"], 3)
        self.assertEqual(rules.check(self.dir, "film", 3)[r["id"]]["state"], "kept")
        self.assertEqual(rules.check(self.dir, "film", 2), {})      # older than the rule
        self.assertEqual(rules.check(self.dir, "film", 6)[r["id"]]["state"], "broken")

    def test_length_words_and_what_the_person_accepts(self):
        self.saved(self.film("1.mp4", length=4), self.film("2.mp4", length=6))
        long = rules.add(self.dir, "film", "length", 1, seconds=5)
        rules.add(self.dir, "film", "tell", 1, text="Keep the\n mood calm")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["check", self.dir, "film", "1"]), 0)
            self.assertEqual(cli.main(["check", self.dir, "film", "2"]), 0)
            cli.main(["notes", os.path.join(self.dir, "2.mp4")])
        said = out.getvalue()
        self.assertIn("no problem found: Not longer than 5 seconds", said)
        self.assertIn("RULE BROKEN: Longer than 5 seconds. It lasts 0:06.0", said)
        self.assertIn("Rule for every version: Keep the mood calm", said)
        self.assertIn("V2 broke a rule, put it right: Longer than 5 seconds", said)
        rules.fine(self.dir, "film", long["id"], 2)
        self.assertEqual(rules.broken(self.dir, "film", 2), [])
        rules.fine(self.dir, "film", long["id"], 2, on=False)
        self.assertEqual(len(rules.broken(self.dir, "film", 2)), 1)
        rules.add(self.dir, "film", "length", 2, seconds=60)      # replaces the one before
        self.assertEqual([r["kind"] for r in rules.rules(self.dir, "film")], ["tell", "length"])

    def test_a_separate_video_keeps_the_rules(self):
        self.saved(self.film("1.mp4"), self.film("2.mp4", length=7))
        rules.add(self.dir, "film", "logo", 2, box=self.BOX, at=2)
        rules.add(self.dir, "film", "ending", 2, seconds=2)
        path, key, _ = history.fork(self.dir, "film", 2)
        home = os.path.dirname(path)
        self.assertEqual([(r["kind"], r["version"]) for r in rules.rules(home, key)], [("logo", 1), ("ending", 1)])
        self.assertEqual([x["state"] for x in rules.check(home, key, 1).values()], ["kept", "kept"])
        self.assertIn("My logo must always be there", library.request(path, key, history.version(home, key, 1), "shorter", "cutwillow"))

    def test_all_rules_off_and_on_again(self):
        self.saved(self.film("1.mp4"))
        rules.add(self.dir, "film", "length", seconds=5)
        self.assertEqual(len(rules.broken(self.dir, "film", 1)) + len(rules.check(self.dir, "film", 1)), 1)
        rules.pause(self.dir, "film", True)
        self.assertEqual((rules.rules(self.dir, "film"), rules.shown(self.dir, "film")["rules"], rules.check(self.dir, "film", 1)), ([], [], {}))
        self.assertEqual(len(rules.shown(self.dir, "film", paused=True)["rules"]), 1)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["notes", os.path.join(self.dir, "1.mp4")])
        self.assertNotIn("Rule for", out.getvalue())
        rules.pause(self.dir, "film", False)
        self.assertEqual(len(rules.rules(self.dir, "film")), 1)

    def test_a_set_of_rules_works_on_other_videos(self):
        self.saved(self.film("1.mp4"))
        rules.add(self.dir, "film", "logo", 1, box=self.BOX, at=2)
        rules.add(self.dir, "film", "length", seconds=60)
        short = rules.new_set(self.dir, "film", " Short  videos ")
        rules.add(self.dir, "film", "tell", text="Keep the mood calm")      # goes into the set too
        self.assertEqual(rules.sets(), [{"id": short, "name": "Short videos", "small": "Logo, at most 1:00, 1 of your own", "logos": 1}])
        history.save(self.film("other.mp4", logo="lt(t,4)"), new=True, title="Other")
        tall = os.path.join(self.dir, "tall.mp4")
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=2", "-c:v", "mpeg4", tall], check=True)
        history.save(tall, new=True, title="Tall")
        rules.use_set(self.dir, "other", short)
        self.assertEqual([r["kind"] for r in rules.rules(self.dir, "other")], ["logo", "length", "tell"])
        found = {r["kind"]: rules.check(self.dir, "other", 1).get(r["id"], {}).get("state") for r in rules.rules(self.dir, "other")}
        self.assertEqual(found, {"logo": "kept", "length": "kept", "tell": None})      # it ends early in the first version, so that is how it is here
        rules.use_set(self.dir, "tall", short)
        self.assertEqual([r["kind"] for r in rules.rules(self.dir, "tall")], ["length", "tell"])      # the logo was learned in a wide video
        rules.add(self.dir, "tall", "length", seconds=30)
        self.assertEqual(rules.sets()[0]["small"], "Logo, at most 30 seconds, 1 of your own")
        self.assertEqual([r["seconds"] for r in rules.rules(self.dir, "other") if r["kind"] == "length"], [60])      # other videos keep theirs
        rules.remove(self.dir, "other", next(r["id"] for r in rules.rules(self.dir, "other") if r["kind"] == "length"))
        self.assertEqual(rules.sets()[0]["small"], "Logo, 1 of your own")
        rules.use_set(self.dir, "other", None)
        rules.add(self.dir, "other", "ending", seconds=2)
        self.assertEqual(rules.sets()[0]["small"], "Logo, 1 of your own")
        lessons = rules.new_set(self.dir, "film", "Lessons", copy=False)
        self.assertEqual((rules.rules(self.dir, "film"), rules.sets()[1]["small"]), ([], "No rules yet"))
        for bad in ("", "short VIDEOS"):
            with self.assertRaises(AppError):
                rules.new_set(self.dir, "film", bad)
        rules.rename_set(lessons, "lessons")
        rules.remove_set(short)
        self.assertEqual([s["name"] for s in rules.sets()], ["lessons"])
        self.assertEqual(len(rules.rules(self.dir, "tall")), 2)
        rules.add(self.dir, "tall", "tell", text="More")      # its set is gone; the video keeps its rules
        with self.assertRaisesRegex(AppError, "any more"):
            rules.use_set(self.dir, "film", short)

    def test_what_cannot_be_a_rule_says_so(self):
        self.saved(self.film("1.mp4", length=3))
        for bad in ({"kind": "logo"}, {"kind": "logo", "box": [0, 0, 1, 1]}, {"kind": "logo", "box": [0.5, 0.5, 0.001, 0.2]}, {"kind": "ending", "seconds": 10}, {"kind": "ending", "seconds": "x"},
                    {"kind": "length", "seconds": 0}, {"kind": "tell", "text": " "}, {"kind": "mood"}):
            with self.assertRaises(AppError, msg=bad):
                rules.add(self.dir, "film", number=1, **bad)
        flat = os.path.join(self.dir, "flat.mp4")
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "color=gray:s=320x180:d=2", "-c:v", "mpeg4", flat], check=True)
        history.save(flat, new=True, title="Flat")
        with self.assertRaisesRegex(AppError, "too little to recognize"):
            rules.add(self.dir, "flat", "logo", 1, box=self.BOX)
        self.assertEqual(rules.rules(self.dir, "film"), [])

    def test_the_window_asks_and_waits(self):
        self.saved(self.film("1.mp4", length=3), self.film("2.mp4", length=5))
        r = rules.add(self.dir, "film", "length", 1, seconds=4)
        q = rules.Queue()
        end = time.time() + 60
        while (a := q.ask(self.dir, "film", 2))["state"] == "working" and time.time() < end:
            time.sleep(0.05)
        self.assertEqual([(x["id"], x["state"], x["fine"]) for x in a["rules"]], [(r["id"], "broken", False)])
        seen = server.describe(os.path.join(self.dir, "2.mp4"))["history"]
        self.assertEqual((seen["rules"][0]["title"], seen["fine"], "learned" in seen["rules"][0]), ("Never longer than 4 seconds", {}, False))

    def test_damaged_rules_do_not_hide_the_video(self):
        self.saved(self.film("1.mp4", length=3))
        files.write_atomic(rules._path(self.dir, "film"), "{")
        self.assertIn("can't be read", server.describe(os.path.join(self.dir, "1.mp4"))["history"]["rulesDamaged"])


class Commands(Base):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def test_music_is_never_suggested(self):
        from cutwillow import cli, setup
        for text in (cli.GUIDE, setup.TEXT):
            self.assertIn("Don't suggest or add music on your own.", text)

    def test_assistant_workflow(self):
        a = self.video("Rev 1.mp4")
        self.assertEqual(self.run_cli("save", a, "--new")[0], 0)
        n = notes.add(a, "trop long ✂", 3)[0]
        self.assertIn(n["id"], self.run_cli("notes", a)[1])
        b = self.video("Rev 2.mp4", b"two")
        code, out = self.run_cli("save", b, "--video", "rev-1", "--prompt", "cut it", "--resolves", n["id"], "--by", "Claude")
        self.assertEqual((code, "V2" in out), (0, True), out)
        self.assertIn("No open notes", self.run_cli("notes", a)[1])
        self.assertIn("asked: cut it", self.run_cli("log", self.dir)[1])
        self.assertIn("intact", self.run_cli("verify", self.dir)[1])
        self.assertEqual(self.run_cli("save", a + "x")[0], 1)

    def test_assistant_uses_projects_forks_and_templates(self):
        files.write_atomic(os.path.join(self.dir, "make.py"), "one")
        files.write_atomic(os.path.join(self.dir, ".env"), "KEY=1")
        a = self.video("Cut.mp4")
        self.assertIn("left out: .env", self.run_cli("save", a, "--new", "--project", self.dir)[1])
        files.write_atomic(os.path.join(self.dir, "make.py"), "two")
        code, out = self.run_cli("restore", self.dir, "cut", "v1")
        self.assertEqual((code, "rescue" in out), (0, True), out)
        self.assertEqual(self.run_cli("rescue", self.dir, "cut", "2")[0], 0)
        self.assertEqual(self.run_cli("fork", self.dir, "cut", "1", "--title", "Other")[0], 0)
        self.assertEqual(self.run_cli("library", "add", "T", "--text", "Say {x}", "--from", self.dir, "cut", "1")[0], 0)
        self.assertIn("template from Cut V1", self.run_cli("library")[1])
        self.assertIn("Say hi", self.run_cli("library", "use", "T", "--set", "x=hi")[1])
        self.assertIn("project: 2 files", self.run_cli("log", self.dir)[1])
        self.assertEqual(self.run_cli("setup", self.dir)[0], 0)

    def test_launcher_runs_from_another_folder(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        r = subprocess.run([sys.executable, os.path.join(root, "cutwillow.pyw"), "guide"], cwd=self.dir, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cutwillow.pyw", r.stdout)

    @unittest.skipUnless(files.tool("ffmpeg") and files.tool("ffprobe"), "ffmpeg is not installed")
    def test_frame_rate(self):
        p = os.path.join(self.dir, "t.mp4")
        subprocess.run([files.tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:r=24:d=1", "-c:v", "mpeg4", p], check=True)
        self.assertEqual(files.probe(p)["fps"], 24)


if __name__ == "__main__":
    unittest.main()
