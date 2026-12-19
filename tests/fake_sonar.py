"""Fake Imagenex DeltaT sonar TCP server for testing."""
import socket
import struct
import threading


class FakeSonar:
    """TCP server replaying canned IMXU responses."""

    IMXD_SIZES = {0: 1152, 1: 128, 2: 128, 3: 128}
    IMXU_SIZE = 8676

    def __init__(self):
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(('127.0.0.1', 0))
        self._srv.listen(1)
        self.port = self._srv.getsockname()[1]
        self._thread = None
        self._done = threading.Event()
        self._pings = 0
        self._partial_transactions = None
        self._drop_after_transactions = None
        self._srv_closed = False

    def start(self, pings=1, partial_transactions=None, drop_after_transactions=None):
        self._pings = pings
        self._partial_transactions = partial_transactions
        self._drop_after_transactions = drop_after_transactions
        self._done.clear()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def restart(self, pings=1):
        if self._thread:
            self._thread.join(timeout=2)
        if self._srv_closed:
            self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._srv.bind(('127.0.0.1', self.port))
            self._srv.listen(1)
            self._srv_closed = False
        self._done.clear()
        self._pings = pings
        self._partial_transactions = None
        self._drop_after_transactions = None
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        self._srv.settimeout(10)
        try:
            conn, _ = self._srv.accept()
        except socket.timeout:
            self._done.set()
            return
        try:
            conn.settimeout(5)
            tx_count = 0
            total_pings = max(self._pings, 1) if self._partial_transactions is None else 1
            for ping_idx in range(total_pings):
                for pkt in range(4):
                    if self._partial_transactions is not None and tx_count >= self._partial_transactions:
                        self._done.set()
                        threading.Event().wait(30)
                        return
                    if self._drop_after_transactions is not None and tx_count >= self._drop_after_transactions:
                        conn.close()
                        self._srv.close()
                        self._srv_closed = True
                        self._done.set()
                        return
                    imxd_size = self.IMXD_SIZES[pkt]
                    self._recv_exact(conn, imxd_size)
                    imxu = bytearray(self.IMXU_SIZE)
                    imxu[0:4] = b'IMXU'
                    struct.pack_into('<H', imxu, 8, pkt)
                    conn.sendall(imxu)
                    tx_count += 1
        except (OSError, socket.timeout):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
            self._done.set()

    @staticmethod
    def _recv_exact(conn, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise OSError("connection closed")
            buf.extend(chunk)
        return buf

    def wait_done(self, timeout=5):
        self._done.wait(timeout)

    def close(self):
        try:
            self._srv.close()
        except OSError:
            pass
        if self._thread:
            self._thread.join(timeout=2)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
