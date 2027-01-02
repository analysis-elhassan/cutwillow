"""Can the speech tool in the app write captions? Real recordings with known words (FLEURS, CC BY 4.0), run on Windows.
python experiments/captions.py MODEL LANGUAGES   Prints word errors, how far the times are off, and the speed."""
import array, csv, difflib, io, json, os, random, statistics, subprocess, sys, tarfile, time, unicodedata, urllib.request, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SP = os.path.join(ROOT, "cutwillow", "speech")
FF = os.path.join(ROOT, "cutwillow", "ffmpeg", "ffmpeg.exe")
HF = "https://huggingface.co/"
RATE = 16000
sys.stdout.reconfigure(encoding="utf-8")


def get(url, to=None):
    for i in range(4):
        try:
            r = urllib.request.urlopen(url, timeout=120)
            if to is None: return r
            with open(to, "wb") as f:
                while b := r.read(1 << 20): f.write(b)
            return to
        except Exception as e:
            print("again", url, e); time.sleep(5)
    sys.exit("no " + url)


def clips(lang, n):
    rows = {}
    for r in csv.reader(io.TextIOWrapper(get(f"{HF}datasets/google/fleurs/resolve/main/data/{lang}/test.tsv"), "utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE):
        rows[r[1]] = r[2]
    out, seen = [], set()
    with tarfile.open(fileobj=get(f"{HF}datasets/google/fleurs/resolve/main/data/{lang}/audio/test.tar.gz"), mode="r|gz") as t:
        for m in t:
            k = os.path.basename(m.name)
            if k in rows and rows[k] not in seen:
                seen.add(rows[k])
                raw = subprocess.run([FF, "-v", "error", "-i", "-", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], input=t.extractfile(m).read(), capture_output=True).stdout
                x = array.array("h", raw)
                top = max(map(abs, x)) or 1
                x = array.array("h", (int(s * 16000 / top) for s in x))
                # where the talking starts and ends
                lev = [max(map(abs, x[i:i + 320])) for i in range(0, len(x) - 320, 320)]
                loud = [i for i, l in enumerate(lev) if l > 1600]
                out.append((x, rows[k], loud[0] * .02, loud[-1] * .02 + .02))
                if len(out) == n: break
    return out


def words(s):
    s = unicodedata.normalize("NFKC", s).lower()
    s = "".join(c for c in s if not "\u064b" <= c <= "\u065f" and c != "\u0640")
    return "".join(" " if unicodedata.category(c)[0] in "PSZ" and c != "'" else c for c in s).replace("'", "").split()


def errors(ref, hyp):
    row = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, 1):
        last, row[0] = row[0], i
        for j, b in enumerate(hyp, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (a != b))
    return row[-1] / max(1, len(ref))


def put(path, x):
    with wave.open(path, "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "")); w.writeframes(x.tobytes())


def run(model, wav, lang, extra):
    t = time.time()
    r = subprocess.run([os.path.join(SP, "whisper-cli.exe"), "-m", model, "-f", wav, "-l", lang, "-ojf", "-of", wav[:-4], "-np", "-t", "4", *extra], cwd=SP, capture_output=True)
    took = time.time() - t
    if r.returncode or not os.path.exists(wav[:-4] + ".json"):
        print("FAILED", r.returncode, r.stderr.decode("utf-8", "replace")[-600:]); return None
    d = json.loads(open(wav[:-4] + ".json", "rb").read().decode("latin-1"), strict=False)
    os.remove(wav[:-4] + ".json")
    ws = []      # [bytes, from, to, chance]
    for s in d["transcription"]:
        fresh = True
        for k in s["tokens"]:
            x = k["text"]
            if x.startswith("[_"): continue
            a, b = k["offsets"]["from"] / 1000, k["offsets"]["to"] / 1000
            if k.get("t_dtw", -1) >= 0 and "-dtw" in extra: a = b = k["t_dtw"] / 100
            if fresh or x.startswith(" ") or not ws: ws.append([x, a, b, k["p"]])
            else: ws[-1][0] += x; ws[-1][2] = b; ws[-1][3] = min(ws[-1][3], k["p"])
            fresh = False
    for w in ws: w[0] = w[0].encode("latin-1").decode("utf-8", "replace")
    return d["result"]["language"], ws, took, [(s["offsets"]["from"] / 1000, s["offsets"]["to"] / 1000, s["text"].encode("latin-1").decode("utf-8", "replace")) for s in d["transcription"]]


def look(name, model, x, parts, lang, extra):
    """parts: [(words, start, end)]"""
    put("t.wav", x)
    r = run(model, os.path.abspath("t.wav"), lang, extra)
    if not r: return
    heard, ws, took, segs = r
    ref = [w for p in parts for w in words(p[0])]
    hyp = [(w, a, b, p) for t, a, b, p in ws for w in words(t)]
    e = errors(ref, [h[0] for h in hyp])
    firsts, lasts, at = {}, {}, 0
    for p in parts:
        n = len(words(p[0])); firsts[at] = p[1]; lasts[at + n - 1] = p[2]; at += n
    ds, de, good, bad = [], [], [], []
    hit = set()
    for i, j, n in difflib.SequenceMatcher(None, ref, [h[0] for h in hyp], False).get_matching_blocks():
        for k in range(n):
            hit.add(j + k)
            if i + k in firsts: ds.append(hyp[j + k][1] - firsts[i + k])
            if i + k in lasts: de.append(hyp[j + k][2] - lasts[i + k])
    sure = [h[3] < .5 for h in hyp]
    wrong = [i for i in range(len(hyp)) if i not in hit]
    f = lambda d: f"median {statistics.median(d):+.2f}s, worst {max(d, key=abs):+.2f}s, over 0.5s: {sum(abs(x) > .5 for x in d)}/{len(d)}" if d else "-"
    long = len(x) / RATE
    print(f"## {name} | detected {heard} | word errors {e * 100:.1f}% of {len(ref)} | {long:.0f}s took {took:.0f}s = {long / took:.1f}x | start {f(ds)} | end {f(de)} | marked unsure {sum(sure)} words, {sum(sure[i] for i in wrong)} of {len(wrong)} wrong ones")
    return segs


def main():
    model, langs = sys.argv[1], sys.argv[2].split(",")
    path = os.path.join(SP, "model.bin") if model == "base-q5_1" else get(f"{HF}ggerganov/whisper.cpp/resolve/main/ggml-{model}.bin", os.path.join(SP, model + ".bin"))
    vad = get(f"{HF}ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin", os.path.join(SP, "vad.bin"))
    print(model, os.path.getsize(path) / 1e6, "MB")
    dtw = {"base-q5_1": "base", "small-q5_1": "small"}.get(model, "large.v3.turbo")
    ways = {"plain": [], "vad": ["--vad", "-vm", vad], "dtw": ["-dtw", dtw, "-nfa"]}
    random.seed(1)
    for lang in langs:
        cs = clips(lang, 70 if lang == "en_us" and model == "base-q5_1" else 18)
        def film(cs, noise=0):
            x, parts = array.array("h", [0] * RATE), []
            for i, (c, text, a, b) in enumerate(cs):
                at = len(x) / RATE
                parts.append((text, at + a, at + b)); x.extend(c)
                x.extend([0] * RATE * (10 if i == 5 else 1))
            return (array.array("h", (max(-32768, min(32767, int(s + random.gauss(0, noise)))) for s in x)) if noise else x), parts
        x, parts = film(cs[:18])
        for w, extra in ways.items():
            segs = look(f"{lang} {w}", path, x, parts, "auto", extra)
            if segs and w == "plain":
                for s in segs[:7]: print("   ", s)
                print("   REF", " / ".join(c[1] for c in cs[:3]))
        if lang == "en_us":
            x, parts = film(cs[:18], 700)
            for w in ("plain", "vad"): look(f"{lang} noisy {w}", path, x, parts, "auto", ways[w])
            if len(cs) > 18:
                x, parts = film(cs)
                for w in ("plain", "vad"): look(f"{lang} long {w}", path, x, parts, "auto", ways[w])
            put("t.wav", array.array("h", (int(random.gauss(0, 500)) for _ in range(RATE * 60))))
            for w in ("plain", "vad"): print("## nobody talks", w, (run(path, os.path.abspath("t.wav"), "auto", ways[w]) or [0]*4)[3])
if __name__ == "__main__":
    main()
