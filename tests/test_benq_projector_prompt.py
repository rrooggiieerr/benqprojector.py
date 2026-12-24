"""Tests the command prompt of BenQProjector.

Projectors on a serial port, and thus also on a serial to network bridge, have a command
prompt. Projectors with an integrated network interface don't. The library assumes a prompt on
a serial port, also behind a serial proxy (rfc2217://, esphome://, esphome-hass://), and detects
it on a socket:// or tcp:// connection, which can be either.

The detection tests use a simulated projector, the default tests don't need a projector.
"""

import pytest

from benqprojector import BenQProjectorSerial, BenQProjectorTelnet

from .simulation import SimulatedProjector

MODEL = "W1110"

network = pytest.mark.parametrize("url", ["network"], indirect=True)


@network
@pytest.mark.parametrize(
    "projector_simulation",
    [
        pytest.param({"prompt": True}, id="bare_prompt"),
        pytest.param(
            {"prompt": True, "prompt_response": b"\r\n>"}, id="newline_prompt"
        ),
        pytest.param(
            {"prompt": True, "prompt_response": b"\x00\r\n>\x00"},
            id="null_padded_prompt",
        ),
        pytest.param({"prompt": True, "delay": 0.05}, id="delayed_prompt"),
    ],
    indirect=True,
)
async def test_detect_prompt(
    projector: BenQProjectorSerial, projector_simulation: SimulatedProjector
) -> None:
    """A projector which answers an empty line with a prompt has a prompt."""
    assert await projector._connect()

    assert await projector._detect_prompt() is True
    assert projector_simulation.received == b"\r"


@network
@pytest.mark.parametrize(
    "projector_simulation",
    [
        pytest.param({"prompt": False}, id="silent"),
        pytest.param({"prompt": False, "no_prompt_response": b"\r\n"}, id="empty_line"),
        pytest.param(
            {"prompt": False, "no_prompt_response": b"*Illegal format#\r\n"},
            id="error_response",
        ),
    ],
    indirect=True,
)
async def test_detect_no_prompt(
    projector: BenQProjectorSerial, projector_simulation: SimulatedProjector
) -> None:
    """A projector which doesn't answer an empty line with a prompt has no prompt."""
    assert await projector._connect()

    assert await projector._detect_prompt() is False
    assert projector_simulation.received == b"\r"


@network
@pytest.mark.simulated_projector(prompt=True, delay=0.5)
async def test_detect_prompt_too_late(
    projector: BenQProjectorSerial, projector_simulation: SimulatedProjector
) -> None:
    """A prompt which arrives after the read timeout is not detected."""
    assert await projector._connect()

    assert await projector._detect_prompt() is False


@network
@pytest.mark.parametrize(
    ("projector_simulation", "has_prompt"),
    [
        pytest.param({"prompt": False}, False, id="integrated_network"),
        pytest.param({"prompt": True}, True, id="serial_bridge"),
    ],
    indirect=["projector_simulation"],
)
async def test_connect_network(
    projector: BenQProjectorSerial,
    projector_simulation: SimulatedProjector,
    has_prompt: bool,
) -> None:
    """On a network connection the prompt is detected, and commands work with and without it."""
    assert projector.has_prompt is None

    assert await projector.connect()

    assert projector.has_prompt is has_prompt
    assert projector.model == "W1110"
    assert await projector.send_command("pow") == "on"


@network
@pytest.mark.parametrize(
    ("projector_simulation", "needs_prompt"),
    [
        pytest.param({"prompt": False}, None, id="integrated_network"),
        pytest.param({"prompt": True}, False, id="serial_bridge"),
    ],
    indirect=["projector_simulation"],
)
async def test_needs_prompt(
    projector: BenQProjectorSerial,
    projector_simulation: SimulatedProjector,
    needs_prompt: bool | None,
) -> None:
    """A projector with a prompt which accepts a command right after the empty line in front of
    it doesn't need the prompt, for a projector without a prompt it doesn't apply."""
    assert projector.needs_prompt is None

    assert await projector.connect()

    assert projector.needs_prompt is needs_prompt


async def test_illegal_format_not_repeated(
    projector: BenQProjectorSerial, projector_simulation: SimulatedProjector
) -> None:
    """Once the projector is known not to need the prompt, a refused command isn't sent again."""
    assert await projector.connect()
    assert projector.needs_prompt is False

    assert await projector.send_command("appmod", "nonsense") is None

    assert projector_simulation.commands.count("*appmod=nonsense#") == 1


@network
@pytest.mark.parametrize(
    ("projector_simulation", "attempts"),
    [
        pytest.param({"prompt": False}, 1, id="no_prompt"),
        pytest.param({"prompt": True}, 2, id="prompt"),
    ],
    indirect=["projector_simulation"],
)
@pytest.mark.simulated_projector(
    raw_responses={"*pow=?#": b"*pow=?#\r\r\n*Illegal format#\r\n"}
)
async def test_illegal_format_keeps_failing(
    projector: BenQProjectorSerial,
    projector_simulation: SimulatedProjector,
    attempts: int,
) -> None:
    """A command which is always refused is sent once more with a prompt, and never without."""
    assert not await projector.connect()

    assert projector_simulation.commands == ["*pow=?#"] * attempts
    assert projector.needs_prompt is None


@pytest.mark.parametrize(
    ("projector_simulation", "prompt_received"),
    [
        pytest.param({"prompt": True, "delay": 0.5}, True, id="late_prompt"),
        pytest.param({"prompt": True, "empty_line_prompt": False}, False, id="silent"),
    ],
    indirect=["projector_simulation"],
)
async def test_wait_for_prompt(
    projector: BenQProjectorSerial,
    projector_simulation: SimulatedProjector,
    prompt_received: bool,
) -> None:
    """The prompt can come later than the read timeout, or not at all."""
    assert await projector._connect()

    assert await projector._wait_for_prompt() is prompt_received
    assert projector_simulation.received == b"\r"


async def test_connect_serial(
    projector: BenQProjectorSerial, projector_simulation: SimulatedProjector
) -> None:
    """On a serial port the projector is assumed to have a prompt."""
    assert projector.has_prompt is True

    assert await projector.connect()

    assert projector.has_prompt is True
    assert projector.model == "W1110"


# Defaults, without a projector


@pytest.mark.parametrize(
    ("serial_port", "expected"),
    [
        ("/dev/ttyUSB0", True),
        ("COM3", True),
        ("socket://projector.local:8000", None),
        ("tcp://projector.local:8000", None),
        ("rfc2217://bridge.local:4000", True),
        ("esphome://bridge.local", True),
        ("esphome-hass://esphome/abc123?port_name=uart0", True),
    ],
)
def test_has_prompt_default(serial_port: str, expected: bool | None) -> None:
    """Serial ports and serial proxies have a prompt, socket:// and tcp:// detect it."""
    projector = BenQProjectorSerial(serial_port, 9600)
    assert projector.has_prompt is expected


def test_telnet_has_prompt() -> None:
    """BenQProjectorTelnet passes has_prompt on and detects it by default."""
    assert BenQProjectorTelnet("projector.local").has_prompt is None
    assert BenQProjectorTelnet("projector.local", has_prompt=True).has_prompt is True


def test_prompt_read_only() -> None:
    """Whether the connection has and the projector needs a prompt can't be changed."""
    projector = BenQProjectorSerial("/dev/ttyUSB0", 9600)
    with pytest.raises(AttributeError):
        projector.has_prompt = False
    with pytest.raises(AttributeError):
        projector.needs_prompt = True
