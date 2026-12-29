# -*- coding: utf-8 -*-
import base64
import json
import os
import socket
import ssl
import struct
import time
from urllib.parse import quote, urlsplit

from .reyhoho_http import USER_AGENT_FIREFOX


def _recv_exact(sock, length):
    data = b''
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise IOError('connection closed')
        data += chunk
    return data


def _read_frame(sock):
    header = _recv_exact(sock, 2)
    first, second = header[0], header[1]
    fin = bool(first & 0x80)
    opcode = first & 0x0F
    masked = bool(second & 0x80)
    length = second & 0x7F
    if length == 126:
        length = struct.unpack('>H', _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack('>Q', _recv_exact(sock, 8))[0]
    mask = _recv_exact(sock, 4) if masked else None
    payload = _recv_exact(sock, length) if length else b''
    if mask:
        payload = bytes(
            byte ^ mask[index % 4] for index, byte in enumerate(payload)
        )
    return fin, opcode, payload


def _send_frame(sock, opcode, payload):
    mask = os.urandom(4)
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header += struct.pack('>H', length)
    else:
        header.append(0x80 | 127)
        header += struct.pack('>Q', length)
    masked = bytes(
        byte ^ mask[index % 4] for index, byte in enumerate(payload)
    )
    sock.sendall(bytes(header) + mask + masked)


def _open_ws(url, timeout):
    parsed = urlsplit(url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == 'wss' else 80)
    path = parsed.path or '/'
    if parsed.query:
        path += '?' + parsed.query
    raw_sock = socket.create_connection((host, port), timeout=timeout)
    if parsed.scheme == 'wss':
        context = ssl.create_default_context()
        sock = context.wrap_socket(raw_sock, server_hostname=host)
    else:
        sock = raw_sock
    sock.settimeout(timeout)
    key = base64.b64encode(os.urandom(16)).decode('ascii')
    request = (
        'GET %s HTTP/1.1\r\n'
        'Host: %s\r\n'
        'User-Agent: %s\r\n'
        'Accept: */*\r\n'
        'Accept-Language: en-US,en;q=0.5\r\n'
        'Accept-Encoding: gzip, deflate, br, zstd\r\n'
        'Sec-WebSocket-Version: 13\r\n'
        'Origin: https://%s\r\n'
        'Sec-WebSocket-Key: %s\r\n'
        'Connection: keep-alive, Upgrade\r\n'
        'Pragma: no-cache\r\n'
        'Cache-Control: no-cache\r\n'
        'Upgrade: websocket\r\n'
        '\r\n'
    ) % (path, host, USER_AGENT_FIREFOX, host, key)
    sock.sendall(request.encode('utf-8'))
    response = b''
    while b'\r\n\r\n' not in response:
        chunk = sock.recv(4096)
        if not chunk:
            raise IOError('handshake failed')
        response += chunk
    first_line = response.split(b'\r\n', 1)[0]
    if b'101' not in first_line:
        raise IOError('websocket upgrade failed: %s' % first_line)
    return sock


def get_alloha_hashes(pnr, pnk, timeout=3.0):
    if not pnr or not pnk:
        return None, None
    url = '%s?sid=%s&v=2.1&t=%d' % (
        pnr,
        quote(pnk, safe=''),
        int(time.time() * 1000),
    )
    sock = None
    try:
        sock = _open_ws(url, timeout)
        message = json.dumps({
            'type': 'playback_start',
            'current_time': 0,
            'resolution': '',
            'track_id': '',
            'speed': 1,
            'subtitle': -1,
            'ts': int(time.time() * 1000),
        })
        _send_frame(sock, 0x1, message.encode('utf-8'))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                fin, opcode, payload = _read_frame(sock)
            except socket.timeout:
                continue
            if opcode == 0x9:
                _send_frame(sock, 0xA, payload)
                continue
            if opcode == 0x8:
                return None, None
            if opcode == 0x1:
                try:
                    data = json.loads(payload.decode('utf-8', 'replace'))
                except ValueError:
                    continue
                if (
                    isinstance(data, dict)
                    and data.get('type') == 'config_update'
                    and data.get('edge_hash')
                ):
                    return (
                        data.get('edge_hash'),
                        data.get('playlist_hash'),
                    )
        return None, None
    except Exception:
        return None, None
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
