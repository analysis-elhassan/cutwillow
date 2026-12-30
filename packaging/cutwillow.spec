# python -m PyInstaller --noconfirm packaging/cutwillow.spec   -> dist/Cutwillow
import os
root = os.path.dirname(SPECPATH)
a = Analysis([os.path.join(root, "cutwillow.pyw")], pathex=[root], datas=[(os.path.join(root, "cutwillow", "web"), "cutwillow/web"), (os.path.join(root, "cutwillow", "sample"), "cutwillow/sample"),
             (os.path.join(root, "LICENSE"), ".")], hiddenimports=["tkinter", "tkinter.filedialog"])
pyz = PYZ(a.pure)
icon = os.path.join(root, "assets", "cutwillow.ico")
window = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Cutwillow", icon=icon, console=False, upx=False)
commands = EXE(pyz, a.scripts, [], exclude_binaries=True, name="cutwillow-cli", icon=icon, console=True, upx=False)
COLLECT(window, commands, a.binaries, a.datas, name="Cutwillow", upx=False)
