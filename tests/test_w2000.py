"""Tests for the BenQ W2000 projector.

The W2000 reports a different model name when it is off, W1110, than when it is on, W2000.

Seen on a W2000 in 3D mode in benqprojector issue #63:

    *appmod=?#  ->  threed
"""

import pytest

from benqprojector import BenQProjectorSerial
from benqprojector.benqexamine import BenQProjectorExamine

from .conftest import assert_examine, expected_features

MODEL = "W2000"
OPTIONS = {
    "raw_responses": {
        "*modelname=?#": {
            "on": b"*modelname=?#\r\n*MODELNAME=W2000#\r\n",
            "off": b"*modelname=?#\r\n*MODELNAME=W1110#\r\n",
        }
    }
}


async def test_model_name_on(projector: BenQProjectorSerial) -> None:
    """When on, the projector is a W2000."""
    assert await projector.connect()

    assert projector.model == "W2000"


@pytest.mark.simulated_projector(values={"pow": "OFF"})
async def test_model_name_off(projector: BenQProjectorSerial) -> None:
    """When off, the projector reports itself as a W1110, and is taken for one."""
    assert await projector.connect()

    assert projector.model == "W1110"


@pytest.mark.simulated_projector(values={"appmod": "THREED"})
async def test_3d_picture_mode(projector: BenQProjectorSerial) -> None:
    """In 3D mode the projector reports threed as a known picture mode."""
    assert await projector.connect()
    await projector.update()

    assert projector.picture_modes is not None
    assert projector.picture_mode == "threed"
    assert projector.picture_mode in projector.picture_modes


async def test_examine(
    projector: BenQProjectorSerial,
    examine: BenQProjectorExamine,
) -> None:
    """Examining the simulated projector finds the features of the W2000."""
    await assert_examine(projector, examine, expected_features(MODEL))
