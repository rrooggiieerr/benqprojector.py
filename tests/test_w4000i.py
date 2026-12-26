"""Tests for the BenQ W4000i projector, also sold as HT4550i, on its integrated network interface.

The W4000i has no prompt and doesn't echo commands. Its answers end with # and nothing after
it, and it spells *Unsupported Item# with a capital I.

Seen in benqprojector.py issue #24:

    *pow=?#\\r  ->  *POW=ON#

Read over LAN on a W4000i reporting HT4550i (homeassistant-benqprojector #81):

    *fan1=?#  ->  *FAN1=1507#
    *fan2=?#  ->  *FAN2=1706#
    *fan3=?#  ->  *FAN3=2014#
    *tmp1=?#  ->  *TMP1=321#
    *led=?#   ->  *LED==ON#
"""

import pytest

from benqprojector import (
    BenQCommand,
    BenQProjector,
    BenQProjectorSerial,
    BenQUnsupportedItemError,
)
from benqprojector.benqexamine import BenQProjectorExamine

from .conftest import assert_examine, expected_features
from .simulation import SimulatedProjector

# The W4000i is on its integrated network interface
pytestmark = pytest.mark.parametrize("url", ["network"], indirect=True)

MODEL = "W4000i"
VALUES = {"macaddr": "0:17:CA:E4:8D:30", "ltim": "140"}
OPTIONS = {
    "prompt": False,
    "echo": False,
    "line_ending": b"",
    "raw_responses": {
        "*ltim2=?#": b"*Unsupported Item#",
        "*led=?#": b"*LED==ON#",
    },
}


async def test_connect(projector: BenQProjectorSerial, hardware: bool) -> None:
    """The projector connects without a prompt and without command echoes."""
    assert await projector.connect()

    assert projector.has_prompt is False
    assert projector.model == "W4000i"
    assert projector.power_status == BenQProjector.POWERSTATUS_ON
    # The unique id is the MAC address
    assert projector.unique_id is not None
    assert projector.unique_id.count(":") == 5
    if not hardware:
        assert projector.unique_id == "0:17:ca:e4:8d:30"


async def test_lamp_time(projector: BenQProjectorSerial, hardware: bool) -> None:
    """An answer which ends with # and nothing after it is read."""
    assert await projector.connect()

    lamp_time = await projector.send_command("ltim")
    assert lamp_time is not None
    assert lamp_time.isdigit()
    if not hardware:
        assert lamp_time == "140"


async def test_unsupported_item(projector: BenQProjectorSerial) -> None:
    """*Unsupported Item#, with a capital I, is an unsupported item."""
    assert await projector.connect()

    with pytest.raises(BenQUnsupportedItemError):
        await projector._send_command(BenQCommand("ltim2"), check_supported=False)


@pytest.mark.parametrize(
    "projector_simulation", [{"model": "W4000i"}, {"model": "HT4550i"}], indirect=True
)
@pytest.mark.simulated_projector(
    values={"fan1": "1507", "fan2": "1706", "fan3": "2014", "tmp1": "321"}
)
async def test_telemetry(
    projector: BenQProjectorSerial, projector_simulation: SimulatedProjector
) -> None:
    """Fan speeds and temperature follow the poll interval, firmware is read once per start."""
    assert await projector.connect()
    assert await projector.send_command("led") == "on"
    assert await projector.send_command("tmp1") == "321"
    expected = {
        "fan1": "1507",
        "fan2": "1706",
        "fan3": "2014",
        "tmp1": 32.1,
        "led": "on",
    }
    for key in expected:
        projector.add_listener(command=key)
    projector.add_listener(command="sysfwversion")
    projector_simulation.raw_responses["*sysfwversion=?#"] = b"*Block item#"
    await projector._poll_states()
    assert {key: projector.values[key] for key in expected} == expected
    assert "sysfwversion" not in projector.values

    del projector_simulation.raw_responses["*sysfwversion=?#"]
    projector_simulation.raw_responses["*led=?#"] = b"*Block item#"
    projector_simulation.raw_responses["*tmp1=?#"] = b"*TMP1=invalid#"
    await projector._poll_states()
    assert projector.values["led"] == "on"
    assert projector.values["tmp1"] == 32.1
    assert "sysfwversion" in projector.values

    projector_simulation.raw_responses["*led=?#"] = b"*LED==OFF#"
    projector_simulation.raw_responses["*fan1=?#"] = b"*FAN1=0#"
    await projector._poll_states()
    assert projector.values["led"] == "off"
    assert projector.values["fan1"] == "0"
    assert projector_simulation.commands.count("*sysfwversion=?#") == 2
    assert "*gamma=?#" not in projector_simulation.commands

    await projector.send_raw_command("*pow=off#")
    await projector._poll_states()
    assert projector_simulation.commands.count("*fan1=?#") == 3
    await projector.send_raw_command("*pow=on#")
    await projector._poll_states()
    assert projector_simulation.commands.count("*sysfwversion=?#") == 3
    assert "tmp1" not in projector.values


async def test_examine(
    projector: BenQProjectorSerial,
    examine: BenQProjectorExamine,
) -> None:
    """Examining finds the commands and modes of the configuration, without echoes."""
    await assert_examine(projector, examine, expected_features(MODEL))
