import socket

import pytest


def test_tests_cannot_open_network_connections():
    with pytest.raises(RuntimeError, match="network access"):
        socket.create_connection(("127.0.0.1", 11111), timeout=1)
