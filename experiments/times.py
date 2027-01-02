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
x, true = array.array("h", [0] * RATE), []
for who in random.sample(sorted(by), min(24, len(by))):
    a, w = random.choice(by[who]); at = len(x) / RATE
    x.extend(array.array("h", subprocess.run([FF, "-v", "error", "-i", "-", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], input=a, capture_output=True).stdout)); x.extend([0] * (RATE // 2))
    true += [(words(q["word"])[0], at + q["start"], at + q["end"]) for q in w if words(q["word"])]
put("v.wav", x)
subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=navy:s=320x180:r=25", "-i", "v.wav", "-shortest", "-c:v", "mpeg4", "-c:a", "aac", "v.mp4"], check=True)
heard, real = [], captions._lines
def spy(ws, most): heard[:] = ws; return real(ws, most)
captions._lines = spy
captions.write_down("v.mp4", "en")
hyp = [(words(w[0])[0], w[1], w[2], w[3]) for w in heard if words(w[0])]
pairs = [(true[i + k], hyp[j + k]) for i, j, n in difflib.SequenceMatcher(None, [q[0] for q in true], [q[0] for q in hyp], False).get_matching_blocks() for k in range(n)]
ds = [b[1] - a[1] for a, b in pairs]; ab = sorted(map(abs, ds)); n = len(ab)
print(f"## {len(x)/RATE:.0f} s, {len(true)} words, matched {n}; start error: median {statistics.median(ds):+.3f}, half within {ab[n//2]:.3f}, 80% within {ab[n*8//10]:.3f}, 90% within {ab[n*9//10]:.3f}, 95% within {ab[n*95//100]:.3f}")
for m in (.05, .1, .15, .2, .3, .5): print(f"## within {m}: {sum(q <= m for q in ab)/n*100:.0f}%")
mid = [(a, b) for a, b in pairs]; print("## the right word is lit in the middle of a spoken word:", round(100 * sum(b[1] <= (a[1] + a[2]) / 2 < (hyp[hyp.index(b) + 1][1] if hyp.index(b) + 1 < len(hyp) else 1e9) for a, b in mid) / n), "%")
for a, b in pairs[:25]: print("  ", a[0], round(a[1], 2), round(b[1], 2))
