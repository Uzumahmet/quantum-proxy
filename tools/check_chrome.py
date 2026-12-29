"""Launch only an isolated Chrome profile against the restricted test destination."""
import subprocess
import tempfile
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    result = subprocess.run([r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "--headless","--no-proxy-server","--disable-gpu","--disable-background-networking","--disable-extensions",
        "--user-data-dir="+tmp,"--no-first-run","--dump-dom","https://1.0.0.1/"],
        creationflags=subprocess.CREATE_NO_WINDOW,capture_output=True,timeout=18)
    print("Chrome",result.returncode, "DOM bytes",len(result.stdout),"error",b"ERR_" in result.stdout)
