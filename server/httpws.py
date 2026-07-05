# -*- coding: utf-8 -*-
"""Минимальный HTTP-сервер статики + WebSocket (RFC 6455) на чистой stdlib.

Ни одной внешней зависимости — работает в Termux сразу после `pkg install python`.
"""
import socket, threading, base64, hashlib, struct, os, json, mimetypes, urllib.parse

WS_MAGIC = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

class WSClient:
    def __init__(self, sock, addr):
        self.sock = sock
        self.addr = addr
        self.user_id = None
        self.alive = True
        self._wlock = threading.Lock()

    def send(self, obj):
        if not self.alive:
            return
        try:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            frame = bytearray([0x81])
            n = len(data)
            if n < 126:
                frame.append(n)
            elif n < 65536:
                frame.append(126); frame += struct.pack(">H", n)
            else:
                frame.append(127); frame += struct.pack(">Q", n)
            frame += data
            with self._wlock:
                self.sock.sendall(frame)
        except OSError:
            self.alive = False

    def recv_message(self):
        """Читает один текстовый фрейм (с поддержкой fragmentation/ping)."""
        buf = b""
        while True:
            hdr = self._read(2)
            if hdr is None:
                return None
            fin = hdr[0] & 0x80
            opcode = hdr[0] & 0x0F
            masked = hdr[1] & 0x80
            ln = hdr[1] & 0x7F
            if ln == 126:
                ext = self._read(2)
                if ext is None: return None
                ln = struct.unpack(">H", ext)[0]
            elif ln == 127:
                ext = self._read(8)
                if ext is None: return None
                ln = struct.unpack(">Q", ext)[0]
            if ln > 1 << 20:
                return None
            mask = self._read(4) if masked else b"\x00" * 4
            if mask is None: return None
            payload = self._read(ln) if ln else b""
            if payload is None: return None
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:      # close
                return None
            if opcode == 0x9:      # ping -> pong
                try:
                    with self._wlock:
                        self.sock.sendall(bytes([0x8A, len(payload)]) + payload)
                except OSError:
                    return None
                continue
            if opcode == 0xA:      # pong
                continue
            buf += payload
            if fin:
                try:
                    return json.loads(buf.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    return {}

    def _read(self, n):
        data = b""
        while len(data) < n:
            try:
                chunk = self.sock.recv(n - len(data))
            except OSError:
                return None
            if not chunk:
                return None
            data += chunk
        return data

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except OSError:
            pass


class Server:
    """Один порт: обычные GET — статика, Upgrade: websocket — игровой канал."""
    def __init__(self, host, port, static_dir, ws_handler):
        self.host, self.port = host, port
        self.static_dir = os.path.abspath(static_dir)
        self.ws_handler = ws_handler   # fn(WSClient)

    def serve_forever(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(64)
        while True:
            sock, addr = srv.accept()
            threading.Thread(target=self._handle, args=(sock, addr), daemon=True).start()

    def _handle(self, sock, addr):
        try:
            sock.settimeout(10)
            req = b""
            while b"\r\n\r\n" not in req:
                chunk = sock.recv(4096)
                if not chunk:
                    sock.close(); return
                req += chunk
                if len(req) > 65536:
                    sock.close(); return
            head = req.split(b"\r\n\r\n", 1)[0].decode("latin1")
            lines = head.split("\r\n")
            method, path, _ = lines[0].split(" ", 2)
            headers = {}
            for ln in lines[1:]:
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            if headers.get("upgrade", "").lower() == "websocket":
                self._ws(sock, addr, headers)
            else:
                self._static(sock, method, path)
        except (OSError, ValueError):
            try: sock.close()
            except OSError: pass

    def _ws(self, sock, addr, headers):
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(hashlib.sha1((key + WS_MAGIC).encode()).digest()).decode()
        sock.sendall((
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        sock.settimeout(None)
        client = WSClient(sock, addr)
        try:
            self.ws_handler(client)
        finally:
            client.close()

    def _static(self, sock, method, path):
        path = urllib.parse.unquote(path.split("?", 1)[0])
        if path == "/":
            path = "/index.html"
        full = os.path.abspath(os.path.join(self.static_dir, path.lstrip("/")))
        body, status, ctype = b"Not Found", "404 Not Found", "text/plain"
        if method in ("GET", "HEAD") and full.startswith(self.static_dir) and os.path.isfile(full):
            with open(full, "rb") as f:
                body = f.read()
            status = "200 OK"
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
        hdr = (f"HTTP/1.1 {status}\r\nContent-Type: {ctype}\r\n"
               f"Content-Length: {len(body)}\r\nCache-Control: max-age=3600\r\n"
               "Connection: close\r\n\r\n").encode()
        sock.sendall(hdr + (b"" if method == "HEAD" else body))
        sock.close()
