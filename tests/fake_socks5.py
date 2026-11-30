"""Minimal SOCKS5 server that exercises the tunnel probe end-to-end.

Speaks just enough of RFC 1928 for ``ActiveConnectivityMonitor``: NO_AUTH
greeting, one CONNECT (any ATYP), then the configured behaviour for the HTTP
request that follows. Every byte the client sends is recorded in ``requests``
so tests can assert the exact wire format (e.g. ATYP=0x03 so the remote core
resolves the probe domain and no DNS query leaks on the physical NIC).
"""

import socket
import threading

OK_CONNECT_REPLY = b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x50"
BAD_ATYP_CONNECT_REPLY = b"\x05\x00\x00\x09\x00\x00"
MALFORMED_GREETING_REPLY = b"\x09\x00"


class FakeSocks5Server:
    """Threaded fake SOCKS5 proxy; use as a context manager."""

    def __init__(
        self,
        greeting_reply: bytes = b"\x05\x00",
        connect_reply: bytes = OK_CONNECT_REPLY,
        status: bytes = b"HTTP/1.1 204 No Content\r\n\r\n",
        reply_delay: float = 0.0,
        split_status: bool = False,
        close_after_connect: bool = False,
    ):
        self.greeting_reply = greeting_reply
        self.connect_reply = connect_reply
        self.status = status
        self.reply_delay = reply_delay
        self.split_status = split_status
        self.close_after_connect = close_after_connect
        self.requests = []

        self._socket = socket.socket()
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(8)
        self._socket.settimeout(0.2)
        self.port = self._socket.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        self._stop.set()
        try:
            self._socket.close()
        except OSError:
            pass

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._socket.accept()
            except (TimeoutError, OSError):
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _read_exact(conn: socket.socket, count: int) -> bytes:
        buf = b""
        while len(buf) < count:
            chunk = conn.recv(count - len(buf))
            if not chunk:
                raise ConnectionError("client closed")
            buf += chunk
        return buf

    def _handle(self, conn: socket.socket):
        try:
            with conn:
                conn.settimeout(5.0)
                self.requests.append(self._read_exact(conn, 3))  # greeting
                conn.sendall(self.greeting_reply)
                if self.greeting_reply != b"\x05\x00":
                    return

                head = self._read_exact(conn, 4)
                atyp = head[3]
                if atyp == 0x01:
                    rest = self._read_exact(conn, 4 + 2)
                elif atyp == 0x04:
                    rest = self._read_exact(conn, 16 + 2)
                elif atyp == 0x03:
                    length = self._read_exact(conn, 1)
                    rest = length + self._read_exact(conn, length[0] + 2)
                else:
                    return
                self.requests.append(head + rest)
                conn.sendall(self.connect_reply)

                if self.close_after_connect or self.status is None:
                    return
                self.requests.append(conn.recv(512))  # the HTTP request
                if self.reply_delay:
                    threading.Event().wait(self.reply_delay)
                if self.split_status:
                    half = len(self.status) // 2
                    conn.sendall(self.status[:half])
                    conn.sendall(self.status[half:])
                else:
                    conn.sendall(self.status)
        except (ConnectionError, OSError):
            return
