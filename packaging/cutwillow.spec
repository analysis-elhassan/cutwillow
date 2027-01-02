# python -m PyInstaller --noconfirm packaging/cutwillow.spec   -> dist/Cutwillow
# Run packaging/get_speech.py and packaging/get_ffmpeg.py first: those tools go into the app.
import os
root = os.path.dirname(SPECPATH)
speech = os.path.join(root, "cutwillow", "speech")
if not os.path.isfile(os.path.join(speech, "model.bin")):
    raise SystemExit("Run python packaging/get_speech.py first.")
ffmpeg = os.path.join(root, "cutwillow", "ffmpeg")
if not os.path.isfile(os.path.join(ffmpeg, "ffmpeg.exe")):
    raise SystemExit("Run python packaging/get_ffmpeg.py first.")
system = os.path.join(os.environ["SystemRoot"], "System32")      # Microsoft's C++ files, which a new PC may not have
runtime = [(os.path.join(system, n + ".dll"), "cutwillow/speech") for n in ("msvcp140", "vcruntime140", "vcruntime140_1", "vcomp140")]
a = Analysis([os.path.join(root, "cutwillow.pyw")], pathex=[root], datas=[(os.path.join(root, "cutwillow", "web"), "cutwillow/web"), (os.path.join(root, "cutwillow", "sample"), "cutwillow/sample"), (os.path.join(root, "cutwillow", "fonts"), "cutwillow/fonts"),
             (speech, "cutwillow/speech"), (ffmpeg, "cutwillow/ffmpeg"), (os.path.join(root, "THIRD-PARTY.md"), "."), *runtime, (os.path.join(root, "LICENSE"), ".")], hiddenimports=["tkinter", "tkinter.filedialog"])
pyz = PYZ(a.pure)
icon = os.path.join(root, "assets", "cutwillow.ico")
window = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Cutwillow", icon=icon, console=False, upx=False)
commands = EXE(pyz, a.scripts, [], exclude_binaries=True, name="cutwillow-cli", icon=icon, console=True, upx=False)
COLLECT(window, commands, a.binaries, a.datas, name="Cutwillow", upx=False)
