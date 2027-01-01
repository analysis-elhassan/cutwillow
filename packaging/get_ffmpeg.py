"""Fetch FFmpeg into cutwillow/ffmpeg: python packaging/get_ffmpeg.py

It compares versions, finds and cuts silences, and reads the length and frame rate of videos. This is an unchanged LGPL build (no GPL parts), run
as a separate program. It is too big for the repository, so it is fetched once and checked against a known hash.
With --source it also fetches FFmpeg's matching source code into dist, which goes next to the installer in a release."""
import io, os, sys, urllib.request, zipfile
from get_speech import fetch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(ROOT, "cutwillow", "ffmpeg")
# The last build of each month is kept for two years. Move to a newer one before October 2028.
BUILD = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/ffmpeg-n9.0.2-39-g7adfbe40dc-win64-lgpl-shared-9.0.zip",
         "e907b01fa4783913151237e37df2a10fa97d99a1598a021bf59d4ae62ffed4c0")
SOURCE = "https://github.com/FFmpeg/FFmpeg/archive/7adfbe40dc.tar.gz"


def main():
    os.makedirs(HOME, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(fetch(*BUILD))) as z:
        for item in z.infolist():
            name = os.path.basename(item.filename)
            if name in ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt") or ("/bin/" in item.filename and name.endswith(".dll")):
                with open(os.path.join(HOME, name), "wb") as f:
                    f.write(z.read(item))
    print("Ready:", HOME)
    if "--source" in sys.argv:
        os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
        with urllib.request.urlopen(SOURCE, timeout=120) as r, open(os.path.join(ROOT, "dist", "ffmpeg-source.tar.gz"), "wb") as f:
            f.write(r.read())
        print("Source code: dist/ffmpeg-source.tar.gz")


if __name__ == "__main__":
    main()
