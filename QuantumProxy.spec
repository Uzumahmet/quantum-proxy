# -*- mode: python ; coding: utf-8 -*-
engine = "build/route-engine/sing-box-1.14.12-windows-amd64/"
a = Analysis(["main.py"], datas=[("installer/ENGINE-NOTICE.txt","route-engine"), (engine+"sing-box.exe","route-engine"), (engine+"LICENSE","route-engine"), ("web","web"), ("proxy_ikon.ico",".")],
             hiddenimports=["webview.platforms.edgechromium", "webview.platforms.winforms", "psutil"],
             excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "matplotlib", "numpy", "pandas"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="QuantumProxy",
          console=False, icon="proxy_ikon.ico", upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="QuantumProxy")
