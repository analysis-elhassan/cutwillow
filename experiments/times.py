"""How exact are the times of single words? Real recordings (LibriSpeech, CC BY 4.0) with word times made by the Montreal Forced Aligner."""
import array, collections, difflib, io, json, os, random, statistics, subprocess, sys, urllib.request
from fleurs import RATE, ROOT, FF, get, put, words
sys.path.insert(0, ROOT)
from cutwillow import captions
import pyarrow.parquet as pq
REPO = "datasets/gilkeyio/librispeech-alignments"
found = []
def walk(path=""):
    for f in json.load(get(f"https://huggingface.co/api/{REPO}/tree/main{path}")):
        if f["type"] == "directory": walk("/" + f["path"])
        elif f["path"].endswith(".parquet"): found.append((f["path"], f["size"]))
walk(); print("##", found[:12])
path = next(p for p, _ in sorted(found, key=lambda x: x[1]) if "dev" in p and ("clean" in p or "other" in p))
get(f"https://huggingface.co/{REPO}/resolve/main/{path}", "d.parquet")
t = pq.ParquetFile("d.parquet"); print("##", path, t.schema_arrow.names, t.metadata.num_rows)
random.seed(4); by = collections.defaultdict(list)
for g in range(t.num_row_groups):
    for r in t.read_row_group(g).to_pylist():
        w = [x for x in (r.get("words") or []) if x["word"].strip() and x["word"] not in ("<eps>", "sil", "<unk>")]
        who = r.get("speaker_id") or str(r.get("id", "")).split("-")[0]
        if w and 6 < w[-1]["end"] < 20: by[who].append((r["audio"]["bytes"], w))
print("## speakers", len(by), "example", next(iter(by.values()))[0][1][:3])
import zlib, base64
model = "small" if "better" in sys.argv else "base"
if model == "small":
    b = captions.Better(); b.start()
    import time
    while b.look()["stage"] == "downloading": time.sleep(1)
    captions.BETTER_FOR = ["en"]
raw, old = [], captions._read
def spy(name):
    with open(name, "rb") as f: d = json.loads(f.read().decode("latin-1"), strict=False)
    raw.append([os.path.basename(name), [[k["text"], k["t_dtw"]] for g in d["transcription"] for k in g["tokens"] if not k["text"].startswith("[_")]])
    return old(name)
captions._read = spy
keep, real = [], captions._lines
captions._lines = lambda ws, most: (keep.append([list(w) for w in ws]), real(ws, most))[1]
import wave
for seed in (4, 9):
    random.seed(seed); raw.clear(); keep.clear()
    x, true = array.array("h", [0] * RATE), []
    for who in random.sample(sorted(by), min(20, len(by))):
        a, w = random.choice(by[who]); at = len(x) / RATE
        x.extend(array.array("h", subprocess.run([FF, "-v", "error", "-i", "-", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], input=a, capture_output=True).stdout)); x.extend([0] * (RATE // 2))
        true += [(words(q["word"])[0], round(at + q["start"], 2), round(at + q["end"], 2)) for q in w if words(q["word"])]
    put("v.wav", x)
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=navy:s=320x180:r=25", "-i", "v.wav", "-shortest", "-c:v", "mpeg4", "-c:a", "aac", "v.mp4"], check=True)
    captions.write_down("v.mp4", "en")
    groups = captions._group(captions._divide(captions._talking("v.mp4"), x))
    env = [max(map(abs, x[i:i + RATE // 100])) >> 6 for i in range(0, len(x) - RATE // 100, RATE // 100)]
    print(f"@@{model}{seed} " + base64.b64encode(zlib.compress(json.dumps({"true": true, "raw": raw, "groups": groups, "words": keep[-1], "env": env}).encode())).decode(), flush=True)
