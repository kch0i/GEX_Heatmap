import socket

import pytest


def test_tests_cannot_open_network_connections():
    with pytest.raises(RuntimeError, match="network access"):
        socket.create_connection(("127.0.0.1", 11111), timeout=1)


def test_tests_cannot_connect_tcp_socket():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        with pytest.raises(RuntimeError, match="network access"):
            sock.connect(("127.0.0.1", 11111))
        with pytest.raises(RuntimeError, match="network access"):
            sock.connect_ex(("127.0.0.1", 11111))


def test_tests_cannot_send_udp_datagram():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        with pytest.raises(RuntimeError, match="network access"):
            sock.sendto(b"ping", ("127.0.0.1", 11111))


def test_tests_cannot_resolve_dns():
    with pytest.raises(RuntimeError, match="network access"):
        socket.getaddrinfo("example.com", 80)
