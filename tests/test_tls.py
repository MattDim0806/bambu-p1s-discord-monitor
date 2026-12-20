import socket
import ssl

import pytest
from tls_helper import SERIAL, TlsServer, make_certs

from p1s_monitor.tls import make_context


def handshake(context, port):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        # 與 paho 相同：傳入 IP 當 server_hostname
        with context.wrap_socket(raw, server_hostname="127.0.0.1") as conn:
            return conn.recv(2)


def test_tls_accepts_matching_serial(tmp_path):
    ca, server = make_certs(tmp_path)
    with TlsServer(server, lambda conn: conn.sendall(b"ok")) as srv:
        assert handshake(make_context(SERIAL, ca), srv.port) == b"ok"


def test_tls_rejects_wrong_serial(tmp_path):
    ca, server = make_certs(tmp_path, cn="OTHER")
    with TlsServer(server, lambda conn: None) as srv:
        with pytest.raises(ssl.SSLCertVerificationError):
            handshake(make_context(SERIAL, ca), srv.port)


def test_tls_rejects_unknown_ca(tmp_path):
    _, server = make_certs(tmp_path / "a")
    other_ca, _ = make_certs(tmp_path / "b")
    with TlsServer(server, lambda conn: None) as srv:
        with pytest.raises(ssl.SSLCertVerificationError):
            handshake(make_context(SERIAL, other_ca), srv.port)


def test_bundled_ca_loads():
    context = make_context(SERIAL)
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert len(context.get_ca_certs()) >= 1
