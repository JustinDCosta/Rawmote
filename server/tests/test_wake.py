import socket

import pytest

from rawmote import wake


def test_magic_packet_is_six_ff_then_sixteen_addresses():
    packet = wake.magic_packet("02-4A-6F-10-9C-3E")
    assert packet[:6] == b"\xff" * 6
    assert packet[6:] == bytes.fromhex("024a6f109c3e") * 16
    assert len(packet) == 102


@pytest.mark.parametrize("bad", ["", "02:4a:6f", "not a mac", "02:4a:6f:10:9c:3e:00"])
def test_bad_addresses_are_refused(bad):
    with pytest.raises(ValueError, match="not a network card"):
        wake.normalise_mac(bad)


def test_the_signal_really_leaves(monkeypatch):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.settimeout(2)
        monkeypatch.setattr(wake, "PORTS", (listener.getsockname()[1],))
        wake.send(["02:4a:6f:10:9c:3e"], "127.0.0.1")
        assert listener.recv(200) == wake.magic_packet("02:4a:6f:10:9c:3e")
