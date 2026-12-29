"""Render real portal templates with inert sample data for visual QA."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.guest_portal import SHELL
from core.portal_tls import render


def run():
    chrome = Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"
    accounts = SimpleNamespace(status=lambda key: None)
    book = SimpleNamespace(accounts=accounts, key=lambda mac: mac, nonce=lambda mac: "preview")
    portal = SimpleNamespace(host="portal.example.org", book=book)
    page = SimpleNamespace(headers={"Host": portal.host}, server=SimpleNamespace(portal=portal),
                           reply=lambda status, body: body)
    output = ROOT / "build" / "portal-preview"
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        for name,path,dark,size in [("login","/",True,"390,760"),("register","/register",False,"390,880")]:
            page.path = path
            html = render(page,"preview",False,SHELL)
            source = tmp / (name+".html")
            source.write_text(html, encoding="utf8")
            frame = tmp / "frame.html"
            width,height = size.split(",")
            frame.write_text(f'<!doctype html><style>body{{margin:0}}iframe{{border:0;display:block}}</style><iframe width="{width}" height="{height}" src="{source.name}"></iframe>', encoding="utf8")
            subprocess.run([str(chrome),"--headless","--disable-gpu","--no-first-run","--disable-extensions",
                            "--disable-background-networking","--user-data-dir="+str(tmp/name),
                            "--force-device-scale-factor=1","--window-size="+size, "--screenshot="+str(output/(name+".png")),
                            *(["--force-dark-mode"] if dark else []),frame.as_uri()],
                           cwd=output,check=True,timeout=25)
            assert (output/(name+".png")).is_file()

if __name__=="__main__":
    run()
