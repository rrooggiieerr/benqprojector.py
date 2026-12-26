"""Tests for the BenQ W5700 projector on a serial to network bridge.

The W5700 answers an empty line with the prompt in standby, but not when it's on. Then it also
ignores the command that follows the empty line. A command sent as specified, with <CR> in
front of it, always works. After it's turned off it still answers that it's on for about 13
seconds.

Described in benqprojector.py pull request #58:

    *freeze=?#  ->  >*freeze=?#\\r\\r\\nUnsupported item\\r\\n
"""

from typing import Any

import pytest

from benqprojector import (
    BenQCommand,
    BenQProjector,
    BenQProjectorSerial,
    BenQUnsupportedItemError,
)

from .simulation import SimulatedProjector

# The W5700 is on a serial to network bridge, on a serial port the prompt isn't detected
pytestmark = pytest.mark.parametrize("url", ["network"], indirect=True)


class W5700Projector(SimulatedProjector):
    """A simulated projector which ignores the command after an empty line when it's on."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initializes a simulated W5700."""
        super().__init__(*args, **kwargs)
        self.ignored: list[bytes] = []
        self._ignore_next = False

    def receive(self, data: bytes) -> None:
        """Handles what the library sent, an empty line arrives separate from a command."""
        if self._ignore_next:
            self._ignore_next = False
            self.ignored.append(data)
            return
        self._ignore_next = data == b"\r" and self.power == "on"
        super().receive(data)

    def answer(self, line: str) -> str:
        """The projector's answer, it still reports to be on after it's turned off."""
        answer = super().answer(line)
        if line.lower() == "*pow=off#":
            self._values["pow"] = "ON"
        return answer


PROJECTOR_CLASS = W5700Projector
MODEL = "W5700"
VALUES = {"pow": "ON"}
OPTIONS = {
    "prompt": True,
    "empty_line_prompt": {"on": False, "off": True},
    "raw_responses": {"*freeze=?#": b">*freeze=?#\r\r\nUnsupported item\r\n"},
}


async def test_connect_on(
    projector: BenQProjectorSerial,
    projector_simulation: W5700Projector,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When it's on the projector connects, also when it ignores the first command."""
    # Don't wait the full response timeout
    monkeypatch.setattr("benqprojector._RESPONSE_TIMEOUT", 0.2)
    assert await projector.connect()

    assert projector_simulation.ignored == [b"\r*pow=?#\r"]
    assert projector.model == "W5700"
    assert projector.power_status == BenQProjector.POWERSTATUS_ON


@pytest.mark.simulated_projector(values={"pow": "OFF"})
async def test_connect_standby(
    projector: BenQProjectorSerial, projector_simulation: W5700Projector
) -> None:
    """In standby the projector connects, and it can be turned on."""
    assert await projector.connect()
    assert projector.has_prompt
    assert projector.power_status == BenQProjector.POWERSTATUS_OFF

    assert await projector.turn_on()
    assert await projector.send_command("pow") == "on"
    assert projector_simulation.ignored == []


async def test_turn_off(
    projector: BenQProjectorSerial, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The projector is powering off, although it still answers that it's on."""
    monkeypatch.setattr("benqprojector._RESPONSE_TIMEOUT", 0.2)
    assert await projector.connect()

    assert await projector.turn_off()
    assert await projector.send_command("pow") == "on"
    assert await projector.update_power()
    assert projector.power_status == BenQProjector.POWERSTATUS_POWERINGOFF

    # It should be off by now, so it wasn't turned off
    projector._poweroff_time = 0
    assert await projector.update_power()
    assert projector.power_status == BenQProjector.POWERSTATUS_ON


async def test_unsupported_item(
    projector: BenQProjectorSerial, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unsupported item, without * and #, is an unsupported item, the next command works."""
    monkeypatch.setattr("benqprojector._RESPONSE_TIMEOUT", 0.2)
    assert await projector.connect()

    with pytest.raises(BenQUnsupportedItemError):
        await projector._send_command(BenQCommand("freeze"), check_supported=False)
    assert await projector.send_command("pow") == "on"
