# python -m PyInstaller --noconfirm packaging/cutwillow.spec   -> dist/Cutwillow
# Run packaging/get_speech.py and packaging/get_ffmpeg.py first: those tools go into the app.
import os, sys
from PyInstaller.utils.win32.versioninfo import FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo
root = os.path.dirname(SPECPATH)
speech = os.path.join(root, "cutwillow", "speech")
if not os.path.isfile(os.path.join(speech, "model.bin")):
    raise SystemExit("Run python packaging/get_speech.py first.")
ffmpeg = os.path.join(root, "cutwillow", "ffmpeg")
if not os.path.isfile(os.path.join(ffmpeg, "ffmpeg.exe")):
    raise SystemExit("Run python packaging/get_ffmpeg.py first.")
system = os.path.join(os.environ["SystemRoot"], "System32")      # Microsoft's C++ files, which a new PC may not have
runtime = [(os.path.join(system, n + ".dll"), "cutwillow/speech") for n in ("msvcp140", "vcruntime140", "vcruntime140_1", "vcomp140")]
a = Analysis([os.path.join(root, "cutwillow.pyw")], pathex=[root], datas=[(os.path.join(root, "cutwillow", "web"), "cutwillow/web"), (os.path.join(root, "cutwillow", "sample"), "cutwillow/sample"),
             (speech, "cutwillow/speech"), (ffmpeg, "cutwillow/ffmpeg"), (os.path.join(root, "THIRD-PARTY.md"), "."), *runtime, (os.path.join(root, "LICENSE"), "."), (os.path.join(root, "PRIVACY.txt"), ".")], hiddenimports=["tkinter", "tkinter.filedialog"])
pyz = PYZ(a.pure)
sys.path.insert(0, root)
from cutwillow import VERSION
numbers = (*map(int, VERSION.split(".")), 0)


def about(name, what):      # what Windows shows under Properties, Details
    words = {"CompanyName": "Cutwillow contributors", "FileDescription": what, "FileVersion": VERSION, "InternalName": name, "LegalCopyright": "MIT License",
             "OriginalFilename": name + ".exe", "ProductName": "Cutwillow", "ProductVersion": VERSION}
    return VSVersionInfo(ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
                         kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in words.items()])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])])


icon = os.path.join(root, "assets", "cutwillow.ico")
window = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Cutwillow", icon=icon, version=about("Cutwillow", "Cutwillow"), console=False, upx=False)
commands = EXE(pyz, a.scripts, [], exclude_binaries=True, name="cutwillow-cli", icon=icon, version=about("cutwillow-cli", "Cutwillow commands"), console=True, upx=False)
COLLECT(window, commands, a.binaries, a.datas, name="Cutwillow", upx=False)
