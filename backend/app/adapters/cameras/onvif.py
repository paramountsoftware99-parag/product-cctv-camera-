"""Minimal ONVIF client: WS-Discovery probe and Media GetProfiles/GetStreamUri with
WS-UsernameToken digest authentication. Works only where the server (or Device Gateway)
is on the same network segment as the cameras; multicast does not cross routers/VPNs."""
from __future__ import annotations

import base64
import datetime
import hashlib
import os
import re
import socket
import uuid

import httpx

PROBE = """<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
 xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<e:Header><w:MessageID>uuid:{mid}</w:MessageID><w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
<w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>
<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>"""


def ws_discovery(timeout: float = 3.0) -> list[dict]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.settimeout(timeout)
    found: dict[str, dict] = {}
    try:
        sock.sendto(PROBE.format(mid=uuid.uuid4()).encode(), ("239.255.255.250", 3702))
        while True:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                break
            text = data.decode(errors="ignore")
            xaddrs = re.findall(r"XAddrs>([^<]+)<", text)
            scopes = re.findall(r"Scopes>([^<]+)<", text)
            name = None
            hw = None
            for s in (scopes[0].split() if scopes else []):
                if "/name/" in s:
                    name = s.split("/name/")[-1].replace("%20", " ")
                if "/hardware/" in s:
                    hw = s.split("/hardware/")[-1].replace("%20", " ")
            found[addr[0]] = {"ip": addr[0], "name": name or f"ONVIF camera {addr[0]}", "model": hw,
                              "xaddrs": xaddrs[0].split() if xaddrs else [], "method": "onvif", "device_type": "ip",
                              "connection_type": "onvif"}
    except OSError as e:
        return [{"error": f"ONVIF discovery not possible from this server: {e}"}]
    finally:
        sock.close()
    return list(found.values())


def _security_header(username: str, password: str) -> str:
    nonce = os.urandom(16)
    created = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return (f'<s:Header><Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
            f'<UsernameToken><Username>{username}</Username><Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest}</Password>'
            f'<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</Nonce>'
            f'<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">{created}</Created></UsernameToken></Security></s:Header>')


def _soap(url: str, body: str, username: str | None, password: str | None) -> str:
    env = (f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
           f'{_security_header(username, password or "") if username else ""}<s:Body>{body}</s:Body></s:Envelope>')
    r = httpx.post(url, content=env, headers={"Content-Type": "application/soap+xml; charset=utf-8"}, timeout=6)
    if r.status_code >= 400:
        raise ConnectionError(f"ONVIF request failed (HTTP {r.status_code}). Check username/password and ONVIF port.")
    return r.text


def get_stream_uri(ip: str, port: int, username: str | None, password: str | None, profile: str | None = None) -> str:
    media = f"http://{ip}:{port}/onvif/media_service"
    alt = f"http://{ip}:{port}/onvif/Media"
    body = '<GetProfiles xmlns="http://www.onvif.org/ver10/media/wsdl"/>'
    try:
        text = _soap(media, body, username, password)
    except Exception:  # noqa: BLE001
        media = alt
        text = _soap(media, body, username, password)
    tokens = re.findall(r'Profiles[^>]*token="([^"]+)"', text)
    if not tokens:
        raise ConnectionError("ONVIF device returned no media profiles")
    token = profile if profile in tokens else tokens[0]
    body = ('<GetStreamUri xmlns="http://www.onvif.org/ver10/media/wsdl"><StreamSetup>'
            '<Stream xmlns="http://www.onvif.org/ver10/schema">RTP-Unicast</Stream>'
            '<Transport xmlns="http://www.onvif.org/ver10/schema"><Protocol>RTSP</Protocol></Transport></StreamSetup>'
            f'<ProfileToken>{token}</ProfileToken></GetStreamUri>')
    text = _soap(media, body, username, password)
    m = re.search(r"Uri>([^<]+)<", text)
    if not m:
        raise ConnectionError("ONVIF device did not return a stream URI")
    return m.group(1).replace("&amp;", "&")
