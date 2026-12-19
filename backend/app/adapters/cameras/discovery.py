"""Network discovery: TCP port scan for common camera ports on a /24 (or smaller) subnet."""
from __future__ import annotations

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor

CAMERA_PORTS = {554: "RTSP", 8554: "RTSP", 80: "HTTP", 8000: "Hikvision SDK", 37777: "Dahua", 34567: "XMEye DVR"}


def _probe(ip: str, ports: list[int], timeout: float) -> dict | None:
    open_ports = []
    for p in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            if s.connect_ex((ip, p)) == 0:
                open_ports.append(p)
    if not open_ports or not any(p in (554, 8554, 8000, 37777, 34567) for p in open_ports):
        return None
    guess = "nvr" if any(p in (8000, 37777, 34567) for p in open_ports) else "ip"
    return {"ip": ip, "open_ports": open_ports, "services": [CAMERA_PORTS.get(p, str(p)) for p in open_ports],
            "name": f"Device {ip}", "device_type": guess, "connection_type": "rtsp", "method": "network",
            "port": 554 if 554 in open_ports else (8554 if 8554 in open_ports else None)}


def scan(cidr: str, ports: list[int] | None = None, timeout: float = 0.4) -> list[dict]:
    net = ipaddress.ip_network(cidr, strict=False)
    if net.num_addresses > 256:
        raise ValueError("Scan at most a /24 network (256 addresses) at a time")
    if not net.is_private:
        raise ValueError("Only private networks (e.g. 192.168.x.x) can be scanned")
    ports = ports or list(CAMERA_PORTS)
    with ThreadPoolExecutor(64) as ex:
        res = list(ex.map(lambda ip: _probe(str(ip), ports, timeout), net.hosts()))
    return [r for r in res if r]
