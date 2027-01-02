"""Runs cutwillow/captions.py on films with real voices: python experiments/real.py LANGUAGES [better]"""
import array, base64, difflib, hashlib, json, os, random, statistics, subprocess, sys, time
from fleurs import RATE, ROOT, FF, clips, errors, put, words
sys.path.insert(0, ROOT)
from cutwillow import captions, files, history
OUT = os.path.join(ROOT, "out"); os.makedirs(OUT, exist_ok=True)

def main():
    if "better" in sys.argv:
        b = captions.Better(); b.start()
        while b.look()["stage"] == "downloading": time.sleep(1)
        print("##", b.look())
        if not b.look()["have"]:
            import urllib.request
            d = urllib.request.urlopen(captions.BETTER[0]).read(); print("## REAL SIZE AND SUM", len(d), hashlib.sha256(d).hexdigest())
            os.makedirs(os.path.dirname(captions.better_path()), exist_ok=True); open(captions.better_path(), "wb").write(d)
            captions.BETTER = (captions.BETTER[0], len(d), "")
    random.seed(1)
    for lang in sys.argv[1].split(","):
        cs, x, parts = clips(lang, 20), array.array("h", [0] * RATE), []
        for i, (c, text, a, b) in enumerate(cs):
            at = len(x) / RATE; parts.append((text, at + a, at + b)); x.extend(c); x.extend([0] * RATE * (6 if i == 5 else 1))
        put("v.wav", x)
        d = os.path.join(OUT, lang + " café é"); os.makedirs(d, exist_ok=True)
        tall = lang.startswith("es")
        film = os.path.join(d, f"Talk {lang}.mp4")
        subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={'720x1280' if tall else '1280x720'}:r=30", "-i", "v.wav", "-shortest", "-c:v", "h264_mf", "-c:a", "aac", film], check=True)
        t = time.time(); r = captions.write_down(film, "auto"); took = time.time() - t
        if lang[:2] != r["language"]: print("## WRONG LANGUAGE", lang, r["language"], r.get("why")); r = captions.write_down(film, lang[:2])
        ls = r["lines"]
        ref = [w for p in parts for w in words(p[0])]; hyp = [(w, l["start"]) for l in ls for w in words(l["text"])]
        firsts, at = {}, 0
        for p in parts: firsts[at] = p[1]; at += len(words(p[0]))
        lead = {}; k = 0
        for l in ls: lead[k] = l["start"]; k += len(words(l["text"]))
        ds = [lead[j + firsts_i - i] - firsts[firsts_i] for i, j, n in difflib.SequenceMatcher(None, ref, [h[0] for h in hyp], False).get_matching_blocks() for firsts_i in range(i, i + n) if firsts_i in firsts and j + firsts_i - i in lead]
        bad = [l for a, l in zip(ls, ls[1:]) if l["start"] < a["end"] - .01]
        print(f"## {lang} {'better' if captions.has_better() and lang[:2] in captions.BETTER_FOR else 'app'}: {len(ls)} lines, errors {errors(ref, [h[0] for h in hyp]) * 100:.1f}%, heard {len(hyp)} of {len(ref)}, {len(x) / RATE:.0f}s took {took:.0f}s; starts {len(ds)}/{len(parts)} median {statistics.median(ds) if ds else 0:+.2f} over .5: {sum(abs(q) > .5 for q in ds)}; overlap {len(bad)}; longest {max(len(l['text']) for l in ls)} letters, {max(l['end'] - l['start'] for l in ls):.1f}s; over 25 letters a second {sum(len(l['text']) / (l['end'] - l['start']) > 25 for l in ls)}", flush=True)
        for l in ls[:14]: print("  ", json.dumps(l, ensure_ascii=False))
        t = time.time(); made = captions.add(film, ls, "medium", r["language"]); print(f"## added in {time.time() - t:.1f}s", os.path.basename(made), files.probe(made), [v["summary"] for v in history.lookup(made)["versions"]])
        print("##", os.path.basename(captions.save_file(made, ls)))
        for i, l in enumerate(ls[1:5]):
            subprocess.run([FF, "-v", "error", "-y", "-ss", str((l["start"] + l["end"]) / 2), "-i", made, "-frames:v", "1", "-vf", "scale=iw/2:-2", "-q:v", "6", os.path.join(OUT, f"{lang}-{i}.jpg")], check=True)
            if i < 2: print(f"@@{lang}-{i} " + base64.b64encode(open(os.path.join(OUT, f"{lang}-{i}.jpg"), "rb").read()).decode(), flush=True)
        for n in os.listdir(d):
            if n.endswith(".mp4"): os.remove(os.path.join(d, n))
    # nobody talks: an even noise, and a fan that goes up and down
    put("n.wav", array.array("h", (int(random.gauss(0, 500 + 1500 * (i // RATE % 4 == 0))) for i in range(RATE * 40))))
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30", "-i", "n.wav", "-shortest", "-c:v", "h264_mf", "-c:a", "aac", "n.mp4"], check=True)
    try: print("## nobody talks:", captions.write_down("n.mp4", "en"))
    except files.AppError as e: print("## nobody talks:", e)
main()
