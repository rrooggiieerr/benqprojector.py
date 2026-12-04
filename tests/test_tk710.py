"""Tests for the BenQ TK710 projector on a serial to network bridge.

The TK710 answers an empty line with the prompt in standby and with the lamp on. It echoes
commands in standby. With the lamp on it echoes a command sent after its previous answer, but
not one sent after the prompt that answered a separate empty line. It answers keystone steps, but
applies an absolute keystone value without an answer. Its sharpness only goes to 15 and its
keystone from -30 to 30, which its model file lists as value ranges.

Captured on a real TK710 through an ESPHome serial to network bridge at 115200 baud:

    \\r               ->  >                                  (standby and lamp on)
    *pow=?#\\r        ->  *pow=?#\\r\\r\\n*POW=OFF#\\r\\n           (standby)
    *pow=?#\\r        ->  \\r\\n*POW=ON#\\r\\n                    (lamp on, after the prompt)
    \\r*pow=?#\\r      ->  >*pow=?#\\r\\r\\n*POW=ON#\\r\\n           (lamp on, after an answer)
    *hkeystone=+#\\r  ->  \\r\\n*HKEYSTONE=+#\\r\\n               (after about 0.5 s)
    *hkeystone=-3#\\r ->  \\r\\n                              (applied, no answer)
    *sharp=16#\\r     ->  \\r\\n*Block item#\\r\\n                (out of range)
"""

import pytest

from benqprojector import BenQProjector, BenQProjectorSerial
from benqprojector.benqexamine import BenQProjectorExamine

from .conftest import assert_examine, expected_features

# The TK710 is on a serial to network bridge
pytestmark = pytest.mark.parametrize("url", ["network"], indirect=True)

MODEL = "TK710"
VALUES = {"pow": "ON"}
# With the lamp on an empty line can come where the echo would be
OPTIONS = {"prompt": True, "echo": b"\r\n"}


@pytest.mark.simulated_projector(values={"pow": "OFF"}, echo=True)
async def test_connect_standby(projector: BenQProjectorSerial) -> None:
    """In standby the projector connects with a prompt and is recognised."""
    assert await projector.connect()

    assert projector.has_prompt is True
    assert projector.model == "TK710"
    assert projector.power_status == BenQProjector.POWERSTATUS_OFF


async def test_connect_lamp_on(projector: BenQProjectorSerial) -> None:
    """With the lamp on the projector connects, also when it doesn't echo a command."""
    assert await projector.connect()

    assert projector.has_prompt is True
    assert projector.power_status == BenQProjector.POWERSTATUS_ON
    assert await projector.send_command("pow") == "on"


async def test_keystone_steps(projector: BenQProjectorSerial) -> None:
    """A keystone step is answered and applied, and the step back undoes it."""
    assert await projector.connect()
    keystone = int(await projector.send_command("hkeystone"))
    step, back, stepped = (
        ("-", "+", keystone - 1) if keystone > 0 else ("+", "-", keystone + 1)
    )

    try:
        assert await projector.send_command("hkeystone", step) == step
        assert int(await projector.send_command("hkeystone")) == stepped
    finally:
        if await projector.send_command("hkeystone") == str(stepped):
            assert await projector.send_command("hkeystone", back) == back
    assert int(await projector.send_command("hkeystone")) == keystone


async def test_examine(
    projector: BenQProjectorSerial, examine: BenQProjectorExamine
) -> None:
    """Examining finds the commands of the configuration, and its modes that all.json knows."""
    await assert_examine(projector, examine, expected_features(MODEL))
