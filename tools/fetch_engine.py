"""Fetch a fixed upstream build for local use and verify both hashes."""
from pathlib import Path
import hashlib
import sys
import urllib.request
import zipfile
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from system.app_routes import VERSION, binary

if __name__ == "__main__":
    stem = f"sing-box-{VERSION}-windows-amd64"
    base = ROOT/"build"/"route-engine"/stem
    base.mkdir(parents=True, exist_ok=True)
    archive = ROOT/"build"/(stem+".zip")
    urllib.request.urlretrieve(f"https://github.com/SagerNet/sing-box/releases/download/v{VERSION}/{stem}.zip", archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != "9ac21f14aa2b5e7c9f93109959403fcdbce16932af774e134c34f0ee0da89a47":
        raise SystemExit("SHA256 doğrulaması başarısız.")
    with zipfile.ZipFile(archive) as z:
        for name in ("sing-box.exe", "LICENSE"):
            (base/name).write_bytes(z.read(stem+"/"+name))
    binary()
