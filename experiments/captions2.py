"""Second try: the recording is first divided at its pauses (the app already finds those), and the times come from the pauses and DTW.
python experiments/captions2.py MODEL LANGUAGES"""
import array, difflib, json, os, random, statistics, subprocess, sys, time
from captions import HF, RATE, ROOT, SP, clips, errors, get, put, words
sys.path.insert(0, ROOT)
from cutwillow import silence


def spans(path):
    r = silence.find(path)
    out, at = [], 0.0
    for a, b in r["pauses"]:
        if a - at > .1: out.append([at, a])
        at = b
    if r["duration"] - at > .1: out.append([at, r["duration"]])
    return [] if r.get("why") else out


def groups(sp, most):
    out = []
    for s in sp:
        if out and s[1] - out[-1][0][0] <= most and s[0] - out[-1][-1][1] < 3: out[-1].append(s)
        else: out.append([s])
    return out


def write(model, x, lang, most, dtw):
    put("all.wav", x)
    gs = groups(spans(os.path.abspath("all.wav")), most)
    names, starts = [], []
    for i, g in enumerate(gs):
        a, b = max(0, g[0][0] - .2), g[-1][1] + .2
        names.append(os.path.abspath(f"c{i}.wav")); starts.append(a)
        put(names[-1], x[int(a * RATE):int(b * RATE)])
    if not names: return [], 0, 0
    t = time.time()
    r = subprocess.run([os.path.join(SP, "whisper-cli.exe"), "-m", model, "-l", lang, "-ojf", "-np", "-t", "4", "-dtw", dtw, "-nfa", *[y for n in names for y in ("-f", n)]], cwd=SP, capture_output=True)
    took = time.time() - t
    ws = []
    for g, n, at in zip(gs, names, starts):
        try: d = json.loads(open(n + ".json", "rb").read().decode("latin-1"), strict=False); os.remove(n + ".json")
        except OSError: print("FAILED", n, r.stderr[-300:]); continue
        mine = []
        for s in d["transcription"]:
            fresh = True
            for k in s["tokens"]:
                if k["text"].startswith("[_"): continue
                b = k["t_dtw"] / 100 + at
                if fresh or k["text"].startswith(" ") or not mine: mine.append([k["text"], b, b, k["p"]])
                else: mine[-1][0] += k["text"]; mine[-1][2] = b; mine[-1][3] = min(mine[-1][3], k["p"])
                fresh = False
        # each word belongs to a stretch of talking; the first and last word there take its edges
        where = [min(range(len(g)), key=lambda i: 0 if g[i][0] - .25 <= w[1] <= g[i][1] else min(abs(w[1] - g[i][0]), abs(w[1] - g[i][1]))) for w in mine]
        for i, w in enumerate(mine):
            w[2] = mine[i + 1][1] if i + 1 < len(mine) else g[-1][1]
            if i == 0 or where[i - 1] != where[i]: w[1] = g[where[i]][0]
            if i + 1 == len(mine) or where[i + 1] != where[i]: w[2] = g[where[i]][1]
        ws += mine
    for w in ws: w[0] = w[0].encode("latin-1").decode("utf-8", "replace")
    return ws, took, len(names)


def main():
    model, langs = sys.argv[1], sys.argv[2].split(",")
    path = os.path.join(SP, "model.bin") if model == "base-q5_1" else get(f"{HF}ggerganov/whisper.cpp/resolve/main/ggml-{model}.bin", os.path.join(SP, model + ".bin"))
    dtw = model.split("-")[0]
    random.seed(1)
    for lang in langs:
        cs = clips(lang, 70 if lang == "en_us" else 36)
        def film(cs, noise=0):
            x, parts = array.array("h", [0] * RATE), []
            for i, (c, text, a, b) in enumerate(cs):
                at = len(x) / RATE
                parts.append((text, at + a, at + b)); x.extend(c); x.extend([0] * RATE * (10 if i == 5 else 1))
            return (array.array("h", (max(-32768, min(32767, int(s + random.gauss(0, noise)))) for s in x)) if noise else x), parts
        tries = [("each", 1, cs[:18], 0), ("group", 26, cs, 0)] + ([("group noisy", 26, cs[:18], 700)] if lang == "en_us" else [])
        for name, most, use, noise in tries:
            x, parts = film(use, noise)
            ws, took, n = write(path, x, lang[:2], most, dtw)
            ref = [w for p in parts for w in words(p[0])]
            hyp = [(w, a, b, p) for t, a, b, p in ws for w in words(t)]
            first, last, at = {}, {}, 0
            for p in parts:
                k = len(words(p[0])); first[at], last[at + k - 1] = p[1], p[2]; at += k
            ds, de, hit = [], [], set()
            for i, j, k in difflib.SequenceMatcher(None, ref, [h[0] for h in hyp], False).get_matching_blocks():
                for q in range(k):
                    hit.add(j + q)
                    if i + q in first: ds.append(hyp[j + q][1] - first[i + q])
                    if i + q in last: de.append(hyp[j + q][2] - last[i + q])
            f = lambda d: f"median {statistics.median(d):+.2f}s, worst {max(d, key=abs):+.2f}s, over 0.5s: {sum(abs(x) > .5 for x in d)}/{len(d)}" if d else "-"
            wrong = [i for i in range(len(hyp)) if i not in hit]; sure = [h[3] < .5 for h in hyp]
            print(f"## {model} {lang} {name} ({n} pieces) | word errors {errors(ref, [h[0] for h in hyp]) * 100:.1f}% of {len(ref)}, heard {len(hyp)} | {len(x) / RATE:.0f}s took {took:.0f}s = {len(x) / RATE / max(1, took):.1f}x | start {f(ds)} | end {f(de)} | unsure {sum(sure)}, {sum(sure[i] for i in wrong)} of {len(wrong)} wrong ones", flush=True)
        print("   HEARD", " ".join(w[0].strip() for w in ws[:60])); print("   REF  ", " ".join(c[1] for c in cs[:3]), flush=True)
main()
