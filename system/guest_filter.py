"""Dynamic WFP sublayer scoped to the Windows Wi-Fi Direct hotspot only."""
import ctypes as c
import ipaddress
import json
import os
import uuid
import threading
import time
from system.shell import run_hidden

U32, U64, PTR = c.c_uint32, c.c_uint64, c.c_void_p


class GUID(c.Structure):
    _fields_ = [("value",c.c_ubyte*16)]


def guid(value):
    return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)


V4 = guid("c86fd1bf-21cd-497e-a0bb-17425c885c58")
V6 = guid("f52032cb-991c-46e7-971d-2601459a91ca")
INDEX = guid("667fd755-d695-434a-8af5-d3835a1259bc")
DEST = guid("d9ee00de-c1ef-4617-bfe3-ffd8f5a08957")
SOURCE = guid("b235ae9a-1d64-49b8-a44c-5ff3d9095045")
BLOCK, PERMIT = 4097, 4098


class Display(c.Structure):
    _fields_ = [("name",c.c_wchar_p),("desc",c.c_wchar_p)]


class Blob(c.Structure):
    _fields_ = [("size",U32),("data",PTR)]


class Session(c.Structure):
    _fields_ = [("key",GUID),("display",Display),("flags",U32),("timeout",U32),
                ("pid",U32),("sid",PTR),("user",PTR),("kernel",U32)]


class Sublayer(c.Structure):
    _fields_ = [("key",GUID),("display",Display),("flags",U32),("provider",PTR),
                ("blob",Blob),("weight",c.c_uint16)]


class Value(c.Structure):
    _fields_ = [("type",U32),("value",c.c_size_t)]


class Condition(c.Structure):
    _fields_ = [("field",GUID),("match",U32),("value",Value)]


class Action(c.Structure):
    _fields_ = [("type",U32),("key",GUID)]


class Filter(c.Structure):
    _fields_ = [("key",GUID),("display",Display),("flags",U32),("provider",PTR),("blob",Blob),
                ("layer",GUID),("sub",GUID),("weight",Value),("count",U32),
                ("conditions",c.POINTER(Condition)),("action",Action),("context",U64*2),
                ("reserved",PTR),("id",U64),("effective",Value)]


def hotspot():
    script = """
$ErrorActionPreference='Stop'
$items=@(Get-NetAdapter -IncludeHidden | Where-Object {
 $_.Status -eq 'Up' -and $_.InterfaceDescription -match 'Wi-Fi Direct Virtual' })
if($items.Count -ne 1){exit 1}
$a=$items[0]
$addr=Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 | Where-Object {
 $_.PrefixLength -eq 24 -and $_.IPAddress -eq '192.168.137.1' }
if ($addr -and (Get-Service SharedAccess).Status -eq 'Running'){
 [pscustomobject]@{ip=$addr.IPAddress;idx=$a.ifIndex} | ConvertTo-Json -Compress
}
"""
    try:
        row = json.loads(run_hidden([os.path.join(os.environ["SystemRoot"], r"System32\WindowsPowerShell\v1.0\powershell.exe"),"-NoProfile","-NonInteractive","-Command",script],timeout=12).strip())
        if row["ip"] == "192.168.137.1" and int(row["idx"]) > 0:
            return row["ip"],int(row["idx"])
    except (ValueError,KeyError,TypeError):
        pass
    raise ValueError("Windows Mobil etkin noktasını açın. Portal için 192.168.137.1/24 Wi-Fi Direct adaptörü gerekli.")


def tethered_clients():
    """Query Windows tethering directly, including sleeping phones with expired ARP."""
    from winrt.windows.networking.connectivity import NetworkInformation
    from winrt.windows.networking.networkoperators import NetworkOperatorTetheringManager, TetheringOperationalState
    profile = NetworkInformation.get_internet_connection_profile()
    if not profile:
        return None
    manager = NetworkOperatorTetheringManager.create_from_connection_profile(profile)
    if manager.tethering_operational_state != TetheringOperationalState.ON:
        return None
    clients = {}
    for device in manager.get_tethering_clients():
        mac = bytes.fromhex(device.mac_address.replace("-", "").replace(":", ""))
        if len(mac)!=6 or mac[0]&1 or not any(mac):
            continue
        for name in device.host_names:
            value = name.canonical_name
            if value.startswith("192.168.137."):
                addr = ipaddress.IPv4Address(value)
                if 1 < addr.packed[-1] < 255:
                    clients[str(addr)] = mac.hex()
    return clients


_client_lock = threading.Lock()
_last_clients = (None, 0, {})


def neighbors(index):
    global _last_clients
    with _client_lock:
        old_index, until, previous = _last_clients
        if old_index==index and time.monotonic()<until:
            return previous.copy()
        arp = _arp_clients(index)
        try:
            current = tethered_clients()
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError):
            current = None
        if current is None:
            current = arp
        else:
            # Do not transfer permission when DHCP and the live ARP table disagree.
            current = {ip:mac for ip,mac in current.items() if arp.get(ip,mac)==mac}
        _last_clients = index, time.monotonic()+.35, current
        return current.copy()


def _arp_clients(index):
    """Read only dynamic IPv4 entries on the selected interface, never the uplink."""
    size = U32(0)
    fn = c.windll.iphlpapi.GetIpNetTable
    fn(None,c.byref(size),0)
    if not size.value:
        return {}
    buf = c.create_string_buffer(size.value)
    if fn(buf,c.byref(size),0):
        return {}
    import struct
    found = {}
    for i in range(struct.unpack_from("<I",buf)[0]):
        idx,n,mac,ip,kind = struct.unpack_from("<II8s4sI",buf,4+24*i)
        if idx == index and n == 6 and kind == 3 and not mac[0] & 1 and any(mac[:6]):
            address = str(ipaddress.IPv4Address(ip))
            if address.startswith("192.168.137.") and 1 < ip[3] < 255:
                found[address] = mac[:6].hex()
    return found


class Gate:
    def __init__(self, index, gateway):
        self.dll = c.WinDLL("fwpuclnt.dll")
        self.handle = PTR()
        self.index = index
        self.gateway = gateway
        self.sub = guid(str(uuid.uuid4()))
        self.filters = {}
        self.display = Display("Quantum Proxy - Guest Wi-Fi",None)

    def call(self,name,*args):
        code = getattr(self.dll,"Fwpm"+name+"0")(*args)
        if code:
            raise OSError(f"WFP {name} 0x{code & 0xffffffff:08x}")

    def add(self,layer,permit,field=None,address=None):
        cond = [Condition(INDEX,0,Value(3,self.index))]
        if field is not None:
            cond.append(Condition(field,0,Value(3,int(ipaddress.IPv4Address(address)))))
        rule = Filter()
        rule.display, rule.layer, rule.sub = self.display, layer, self.sub
        rule.weight = Value(1,14 if permit else 1)
        rule.count = len(cond)
        rule.conditions = (Condition*len(cond))(*cond)
        rule.action.type = PERMIT if permit else BLOCK
        identifier = U64()
        self.call("FilterAdd",self.handle,c.byref(rule),None,c.byref(identifier))
        return identifier

    def __enter__(self):
        session = Session(display=self.display,flags=1,timeout=3000)
        self.call("EngineOpen",None,10,None,c.byref(session),c.byref(self.handle))
        try:
            self.call("TransactionBegin",self.handle,0)
            layer = Sublayer(key=self.sub,display=self.display,weight=256)
            self.call("SubLayerAdd",self.handle,c.byref(layer),None)
            self.add(V4,True,DEST,self.gateway)
            self.add(V4,True,DEST,"255.255.255.255")
            self.add(V4,False)
            self.add(V6,False)
            self.call("TransactionCommit",self.handle)
            return self
        except BaseException:
            self.__exit__()
            raise

    def update(self,ips):
        wanted = set(ips)
        if wanted == self.filters.keys():
            return
        new = dict(self.filters)
        self.call("TransactionBegin",self.handle,0)
        try:
            for ip in self.filters.keys() - wanted:
                self.call("FilterDeleteById",self.handle,new.pop(ip))
            for ip in wanted - self.filters.keys():
                new[ip] = self.add(V4,True,SOURCE,ip)
            self.call("TransactionCommit",self.handle)
            self.filters = new
        except BaseException:
            self.dll.FwpmTransactionAbort0(self.handle)
            raise

    def __exit__(self,*args):
        if self.handle:
            self.call("EngineClose",self.handle)
            self.handle = PTR()
