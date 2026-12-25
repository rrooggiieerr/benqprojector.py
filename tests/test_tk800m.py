"""Tests for the BenQ TK800M projector.

The TK800M has a command prompt. When the empty line and the command arrive together it echoes
the command and answers *Illegal format#, sent after the prompt the projector answers the empty
line with it accepts the command. The library learns this from the first command, and from then
on waits for the prompt before sending a command.

Seen through an ESPHome serial proxy in benqprojector issue #77, with \\r*pow=?#\\r sent at once:

    Response: *pow=?#
    Response:
    Response: *Illegal format#

Captured during HDR10 playback on a TK800M:

    *appmod=?#  ->  *APPMOD=HDR10#
"""

from itertools import pairwise
from typing import Any

import pytest

from benqprojector import BenQProjectorSerial
from benqprojector.benqexamine import BenQProjectorExamine

from .conftest import assert_examine, expected_features
from .simulation import ILLEGAL_FORMAT, SimulatedProjector

MODEL = "TK800M"
VALUES = {"pow": "ON"}


class TK800MProjector(SimulatedProjector):
    """A TK800M, which refuses a command that arrives together with the empty line in front of it."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # How often a command arrived together with the empty line in front of it
        self.refused = 0
        self._refuse_next = False

    def receive(self, data: bytes) -> None:
        lines = (self._buffer + data).split(b"\r")[:-1]
        if any(
            not line and next_line.startswith(b"*")
            for line, next_line in pairwise(lines)
        ):
            self._refuse_next = True
            self.refused += 1
        super().receive(data)

    def answer(self, line: str) -> str:
        if self._refuse_next:
            self._refuse_next = False
            return ILLEGAL_FORMAT
        return super().answer(line)


PROJECTOR_CLASS = TK800MProjector


async def test_power(projector: BenQProjectorSerial) -> None:
    """The power state is read when connecting and after."""
    assert await projector.connect()

    assert await projector.send_command("pow") == "on"


@pytest.mark.simulated_projector(values={"appmod": "HDR10"})
async def test_hdr10_picture_mode(projector: BenQProjectorSerial) -> None:
    """The TK800M reports HDR10 without offering it as a selectable picture mode."""
    assert await projector.connect()
    await projector.update()

    assert projector.picture_mode == "hdr10"
    assert projector.read_only_picture_modes is not None
    assert projector.picture_mode in projector.read_only_picture_modes
    assert projector.picture_modes is not None
    assert projector.picture_mode not in projector.picture_modes


async def test_needs_prompt(
    projector: BenQProjectorSerial, projector_simulation: TK800MProjector
) -> None:
    """The first command is refused, after which commands are sent after the prompt."""
    assert await projector.connect()

    assert projector.needs_prompt is True
    assert projector_simulation.refused == 1

    lamp_time = await projector.send_command("ltim")
    assert lamp_time is not None
    assert lamp_time.isdigit()
    assert projector_simulation.refused == 1


async def test_examine(
    projector: BenQProjectorSerial,
    examine: BenQProjectorExamine,
) -> None:
    """Examining finds the commands and modes of the configuration."""
    await assert_examine(projector, examine, expected_features(MODEL))
