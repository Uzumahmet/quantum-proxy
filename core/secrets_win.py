"""Windows kullanıcı hesabına bağlı DPAPI koruması."""
import base64
import ctypes as c


class Blob(c.Structure):
    _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]


def _convert(raw, protect):
    buf = c.create_string_buffer(raw)
    src = Blob(len(raw), c.addressof(buf))
    dst = Blob()
    dll = c.WinDLL("crypt32", use_last_error=True)
    fn = dll.CryptProtectData if protect else dll.CryptUnprotectData
    if not fn(c.byref(src), None, None, None, None, 1, c.byref(dst)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(dst.data, dst.size)
    finally:
        c.memset(dst.data, 0, dst.size)
        c.windll.kernel32.LocalFree(c.c_void_p(dst.data))


def reveal(token):
    return _convert(base64.b64decode(token, validate=True), False).decode() if token else ""


def protect(password):
    if not password:
        return ""
    token = base64.b64encode(_convert(password.encode(), True)).decode()
    if reveal(token) != password:
        raise OSError("Parola koruması doğrulanamadı")
    return token
