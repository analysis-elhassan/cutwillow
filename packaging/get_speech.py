"""Fetch the free speech tool behind the Talk button into cutwillow/speech: python packaging/get_speech.py

It is whisper.cpp (MIT) with OpenAI's Whisper "base" model (MIT). Everything runs on this computer.
The files are too big for the repository, so they are fetched once from their authors and checked against known hashes."""
import hashlib, io, os, sys, urllib.request, zipfile

HOME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cutwillow", "speech")
TOOL = ("https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip",
        "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b")
MODEL = ("https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-base-q5_1.bin",
         "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898")


def fetch(url, sha256):
    print("Getting", url)
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        sys.exit("That file isn't the one Cutwillow was tested with, so it was not kept: " + url)
    return data


def main():
    os.makedirs(HOME, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(fetch(*TOOL))) as z:
        for item in z.infolist():
            name = os.path.basename(item.filename)
            if name in ("whisper-cli.exe", "whisper.dll") or (name.startswith("ggml") and name.endswith(".dll")):
                with open(os.path.join(HOME, name), "wb") as f:
                    f.write(z.read(item))
    with open(os.path.join(HOME, "model.bin"), "wb") as f:
        f.write(fetch(*MODEL))
    print("Ready:", HOME)


if __name__ == "__main__":
    main()
