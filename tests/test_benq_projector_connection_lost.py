"""
Tests for a lost connection to the BenQ projector.

A dead StreamReader raises the same stored exception on every read. The read coroutine has to
close such a connection instead of reusing it, report the outage once instead of on every poll,
and reconnect once the projector is reachable again.
"""

import asyncio
import logging
import time
from unittest.mock import AsyncMock

import pytest
import serialx

import benqprojector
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

    _read_timeout = 0.05

    def __init__(self) -> None:
        super().__init__()
        self.available = True
        # The connection with this writer looks open, but nothing gets through
        self.silent_writer: asyncio.StreamWriter | None = None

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
        if (
            self._writer is not self.silent_writer
            and self._reader is not None
            and self._reader.exception() is None
        ):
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


async def _start_polling(connection: FakeConnection) -> BenQProjector:
    """Return a projector which is polled every 0.01s."""
    projector = BenQProjector(connection)
    projector._init = False
    projector._has_prompt = False
    projector._interval = 0.01
    await projector._connect()
    projector.add_listener(lambda command, data: None)
    return projector


async def test_silent_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    """A connection which goes silent without an error is replaced."""
    # Don't wait the full response timeout
    monkeypatch.setattr(benqprojector, "_RESPONSE_TIMEOUT", 0.1)
    connection = FakeConnection()
    projector = await _start_polling(connection)

    try:
        await asyncio.sleep(0.2)
        assert projector.power_status == projector.POWERSTATUS_OFF

        # Only a new connection gets answers again
        silent_writer = connection._writer
        connection.silent_writer = silent_writer
        await asyncio.sleep(1)
        assert connection._writer is not silent_writer
        assert projector.power_status == projector.POWERSTATUS_OFF
    finally:
        await projector.disconnect()


async def test_silent_while_powering_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The connection is kept while the projector doesn't answer because it's powering on."""
    monkeypatch.setattr(benqprojector, "_RESPONSE_TIMEOUT", 0.1)
    connection = FakeConnection()
    projector = await _start_polling(connection)

    try:
        await asyncio.sleep(0.2)
        projector._poweron_time = 60
        projector.power_status = projector.POWERSTATUS_POWERINGON
        projector._power_timestamp = time.monotonic()
        silent_writer = connection._writer
        connection.silent_writer = silent_writer
        await asyncio.sleep(1)
        assert connection._writer is silent_writer
        assert projector.power_status == projector.POWERSTATUS_POWERINGON
    finally:
        await projector.disconnect()


async def test_close_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unexpected error while closing the connection doesn't stop the polling."""
    connection = FakeConnection()
    projector = await _start_polling(connection)

    try:
        await asyncio.sleep(0.2)
        monkeypatch.setattr(
            connection._writer,
            "wait_closed",
            AsyncMock(side_effect=RuntimeError("Closing failed")),
        )
        connection.lose(ConnectionResetError("Connection reset"))
        connection.available = True
        await asyncio.sleep(0.5)
        assert projector.connected()
        assert projector.power_status == projector.POWERSTATUS_OFF
    finally:
        await projector.disconnect()


async def test_command_while_replacing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A command which waits for the poll doesn't fail when the connection is replaced."""
    monkeypatch.setattr(benqprojector, "_RESPONSE_TIMEOUT", 0.3)
    connection = FakeConnection()
    projector = BenQProjector(connection)
    projector._init = False
    projector._has_prompt = False
    await projector._connect()
    silent_writer = connection._writer
    connection.silent_writer = silent_writer
    open_connection = connection.open

    async def slow_open() -> bool:
        await asyncio.sleep(0.3)
        return await open_connection()

    monkeypatch.setattr(connection, "open", slow_open)

    poll = asyncio.create_task(projector._poll_states())
    await asyncio.sleep(0.1)
    # Waits until the poll is finished, and is sent over the silent connection
    assert await projector.send_command("pow") is None
    await poll

    assert connection._writer is not silent_writer
    assert await projector.send_command("pow") == "off"
