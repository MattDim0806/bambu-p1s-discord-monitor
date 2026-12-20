"""以 Bambu 的 CA 與印表機序號驗證 TLS 連線。"""

from __future__ import annotations

import ssl
from pathlib import Path

# 來源：https://github.com/Doridian/OpenBambuAPI/blob/main/examples/ca_cert.pem
BAMBU_CA = Path(__file__).with_name("bambu_ca.pem")


class _SerialContext(ssl.SSLContext):
    """憑證的 CN 是序號而不是 IP，因此一律以序號核對。"""

    serial: str

    def wrap_socket(self, sock, *args, **kwargs):
        kwargs["server_hostname"] = self.serial
        return super().wrap_socket(sock, *args, **kwargs)


def make_context(serial: str, ca_path: Path = BAMBU_CA) -> ssl.SSLContext:
    context = _SerialContext(ssl.PROTOCOL_TLS_CLIENT)  # 預設 CERT_REQUIRED 並核對名稱
    context.serial = serial
    context.load_verify_locations(cafile=ca_path)
    return context
