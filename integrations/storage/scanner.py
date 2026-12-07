"""Upload content inspection.

`HeuristicScanner` is NOT a full antivirus. It detects the EICAR test signature and active-content markers in
PDFs (JavaScript, launch actions, embedded files) and quarantines such files. When CLAMAV_SOCKET is configured,
`ClamAVScanner` additionally streams the file to a clamd daemon. Production deployments should run ClamAV or a
managed malware-scanning service.
"""
import re
import socket
import struct
from dataclasses import dataclass

from django.conf import settings

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
PDF_ACTIVE = re.compile(rb"/(JavaScript|JS|Launch|EmbeddedFile|RichMedia|XFA)\b")


@dataclass
class ScanResult:
    clean: bool
    detail: str = ""


class HeuristicScanner:
    name = "heuristic"

    def scan(self, data: bytes, kind: str) -> ScanResult:
        if EICAR in data:
            return ScanResult(False, "EICAR test signature detected")
        if kind == "pdf":
            match = PDF_ACTIVE.search(data)
            if match:
                return ScanResult(False, f"PDF active content marker /{match.group(1).decode()}")
        return ScanResult(True, "heuristic checks passed")


class ClamAVScanner:
    name = "clamav"

    def __init__(self, socket_path):
        self.socket_path = socket_path

    def scan(self, data: bytes, kind: str) -> ScanResult:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(30)
            sock.connect(self.socket_path)
            sock.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), 8192):
                chunk = data[i:i + 8192]
                sock.sendall(struct.pack("!L", len(chunk)) + chunk)
            sock.sendall(struct.pack("!L", 0))
            reply = sock.recv(4096).decode(errors="replace")
        if "FOUND" in reply:
            return ScanResult(False, "ClamAV: " + reply.strip("\0 \n")[:200])
        return ScanResult(True, "ClamAV clean")


def scan_bytes(data: bytes, kind: str) -> ScanResult:
    result = HeuristicScanner().scan(data, kind)
    if not result.clean:
        return result
    if getattr(settings, "CLAMAV_SOCKET", ""):
        return ClamAVScanner(settings.CLAMAV_SOCKET).scan(data, kind)
    return result
