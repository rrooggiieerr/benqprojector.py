"""
Tests for a lost connection to the BenQ projector.

A dead StreamReader raises the same stored exception on every read. The read coroutine has to
close such a connection instead of reusing it, report the outage once instead of on every poll,
and reconnect once the projector is reachable again.
"""

import asyncio
import logging

import pytest
import serialx

from benqprojector import BenQProjector
from benqprojector.benqconnection import BenQConnection, BenQConnectionError


class FakeWriter:
    """StreamWriter which accepts everything."""

    def write(self, data: bytes) -> None:
        """Accept the data."""

    async def drain(self) -> None:
        """Nothing to drain."""

    def close(self) -> None:
        """Nothing to close."""

    async def wait_closed(self) -> None:
        """Nothing to wait for."""


class FakeConnection(BenQConnection):
    """Connection to a projector without prompt which reports to be off."""

    def __init__(self) -> None:
        super().__init__()
        self.available = True

    def __str__(self) -> str:
        return "fake://projector"

    async def open(self) -> bool:
        if not self.available:
            raise BenQConnectionError("Projector not reachable")
        self._reader = asyncio.StreamReader()
        self._writer = FakeWriter()  # type: ignore[assignment]
        return await super().open()

    async def write(self, data: bytes) -> int:
        length = await super().write(data)
        if self._reader is not None and self._reader.exception() is None:
            self._reader.feed_data(data + b"\r\n*POW=OFF#\r\n>")
        return length

    def lose(self, exception: Exception) -> None:
        """Lose the connection the way a StreamReader does."""
        assert self._reader is not None
        self.available = False
        self._reader.set_exception(exception)


def _problems(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.levelno >= logging.WARNING]


@pytest.mark.parametrize(
    "exception",
    [
        serialx.SerialException("Connection lost"),
        ConnectionResetError("Connection reset"),
        OSError("I/O error"),
    ],
)
async def test_connection_lost(
    caplog: pytest.LogCaptureFixture, exception: Exception
) -> None:
    """A lost connection is reported once and restored without a restart."""
    caplog.set_level(logging.DEBUG, logger="benqprojector")
    connection = FakeConnection()
    projector = BenQProjector(connection)
    projector._init = False
    projector._has_prompt = False
    projector._has_to_wait_for_prompt = False
    projector._interval = 0.01
    await projector._connect()
    projector.add_listener(lambda command, data: None)

    try:
        await asyncio.sleep(0.2)
        assert projector.power_status == projector.POWERSTATUS_OFF
        caplog.clear()

        connection.lose(exception)
        # Well over 100 poll intervals
        await asyncio.sleep(1.5)
        assert not projector.connected()
        assert projector.power_status == projector.POWERSTATUS_UNKNOWN
        problems = _problems(caplog)
        assert len(problems) == 1, [record.getMessage() for record in problems]

        caplog.clear()
        connection.available = True
        # The reconnect interval doubles while unreachable, it has reached about 1.3s
        await asyncio.sleep(3)
        assert projector.connected()
        assert projector.power_status == projector.POWERSTATUS_OFF
        assert not _problems(caplog)
        assert any("restored" in record.getMessage() for record in caplog.records)
    finally:
        await projector.disconnect()
