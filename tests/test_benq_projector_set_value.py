# pylint: disable=invalid-name
# pylint: disable=missing-class-docstring
# pylint: disable=missing-function-docstring
# pylint: disable=protected-access
import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from benqprojector import _SET_VALUE_RESPONSE_TIMEOUT, BenQProjector
from benqprojector.benqclasses import BenQBlockedItemError
from benqprojector.benqconnection import BenQConnectionError

VALUE_RANGES = {"sharp": [0, 15], "hkeystone": [-30, 30]}


class FakeProjector(BenQProjector):
    def __init__(self, replies: list[str | None]):
        super().__init__(Mock())
        self.has_prompt = True
        self.value_ranges = VALUE_RANGES
        self.replies = replies
        self.calls = []

    async def _send_command(
        self,
        command,
        check_supported=True,
        lowercase_response=True,
        response_timeout=None,
        lock_held=False,
    ):
        if lock_held:
            return await self._reply(command, response_timeout)
        async with self._connection_lock:
            return await self._reply(command, response_timeout)

    async def _reply(self, command, response_timeout):
        self.calls.append((command.command, command.action, response_timeout))
        await asyncio.sleep(0)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class SilentConnection:
    """
    Behaves like a TK710 through a serial to network bridge.

    It needs a prompt before every command, doesn't echo, ignores a command without a
    prompt, answers a second carriage return with Illegal format and sets an absolute
    hkeystone value without a response.
    """

    def __init__(self):
        self.buffer = bytearray()
        self.value = "0"
        self.sent = []
        self.at_prompt = False

    def is_open(self):
        return True

    async def reset(self):
        self.buffer.clear()
        return True

    async def write(self, data: bytes) -> int:
        self.sent.append(data)
        command = data.strip().decode()
        if not command:
            self.buffer += b"\r\n*Illegal format#\r\n" if self.at_prompt else b">"
            self.at_prompt = not self.at_prompt
        elif self.at_prompt:
            self.at_prompt = False
            if command == "*hkeystone=?#":
                self.buffer += f"\r\n*HKEYSTONE={self.value}#\r\n".encode()
            else:
                self.value = command.removeprefix("*hkeystone=").removesuffix("#")
                self.buffer += b"\r\n"
        return len(data)

    async def read(self, size: int = 1) -> bytes:
        await asyncio.sleep(0)
        chunk = bytes(self.buffer[:size])
        del self.buffer[:size]
        return chunk

    async def readuntil(self, separator=b"\n") -> bytes:
        await asyncio.sleep(0)
        index = self.buffer.find(separator)
        if index < 0:
            return b""
        chunk = bytes(self.buffer[: index + 1])
        del self.buffer[: index + 1]
        return chunk


class SilentProjector(BenQProjector):
    def __init__(self):
        super().__init__(SilentConnection())
        self.has_prompt = True
        self.value_ranges = VALUE_RANGES

    async def _connect(self) -> bool:
        return True


class Test(unittest.IsolatedAsyncioTestCase):
    async def test_confirmed_and_read_back(self):
        projector = FakeProjector(["10", "10"])
        self.assertEqual(await projector.set_value("sharp", 10), 10)
        self.assertEqual(
            projector.calls,
            [
                ("sharp", "10", _SET_VALUE_RESPONSE_TIMEOUT),
                ("sharp", "?", _SET_VALUE_RESPONSE_TIMEOUT),
            ],
        )

    async def test_echo_is_not_trusted(self):
        projector = FakeProjector(["10", "7", "10", "7"])
        self.assertEqual(await projector.set_value("sharp", 10), 7)
        self.assertEqual(len(projector.calls), 4)

    async def test_responses_are_awaited_briefly(self):
        projector = FakeProjector([None, "-3"])
        self.assertEqual(await projector.set_value("hkeystone", -3), -3)
        self.assertEqual(
            projector.calls,
            [
                ("hkeystone", "-3", _SET_VALUE_RESPONSE_TIMEOUT),
                ("hkeystone", "?", _SET_VALUE_RESPONSE_TIMEOUT),
            ],
        )

    async def test_echo_without_read_back_is_not_trusted(self):
        projector = FakeProjector(["10", None, "10", None])
        self.assertIsNone(await projector.set_value("sharp", 10))

    async def test_retry_after_failed_read_back(self):
        projector = FakeProjector(["10", None, "10", "10"])
        self.assertEqual(await projector.set_value("sharp", 10), 10)
        self.assertEqual(len(projector.calls), 4)

    async def test_failed_final_read_back(self):
        projector = FakeProjector([None, "7", None, None])
        projector._polled_values["sharp"] = "7"
        self.assertIsNone(await projector.set_value("sharp", 10))
        self.assertEqual(projector._polled_values, {})

    async def test_invalid_response(self):
        projector = FakeProjector(["+", None, None, None])
        self.assertIsNone(await projector.set_value("sharp", 5))

    async def test_command_without_range(self):
        projector = FakeProjector([])
        self.assertIsNone(await projector.set_value("bri", 50))
        self.assertEqual(projector.calls, [])

    async def test_out_of_range(self):
        projector = FakeProjector([])
        self.assertIsNone(await projector.set_value("sharp", 16))
        self.assertEqual(projector.calls, [])

    async def test_not_an_integer(self):
        projector = FakeProjector([])
        for value in (True, 10.5, "10"):
            with self.subTest(value=value):
                self.assertIsNone(await projector.set_value("sharp", value))
        self.assertEqual(projector.calls, [])

    async def test_command_case(self):
        projector = FakeProjector(["10", "10"])
        self.assertTrue(projector.supports_absolute_value("SHARP"))
        self.assertEqual(await projector.set_value("SHARP", 10), 10)

    async def test_writes_are_serialised(self):
        projector = FakeProjector(["1", "1", "2", "2"])
        await asyncio.gather(
            projector.set_value("sharp", 1), projector.set_value("sharp", 2)
        )
        self.assertEqual(
            [call[:2] for call in projector.calls],
            [("sharp", "1"), ("sharp", "?"), ("sharp", "2"), ("sharp", "?")],
        )

    async def test_polls_wait_for_the_read_back(self):
        projector = FakeProjector(["10", "10", "on"])
        writer = asyncio.create_task(projector.set_value("sharp", 10))
        while not projector._connection_lock.locked():
            await asyncio.sleep(0)
        await projector.send_command("pow")
        await writer
        self.assertEqual(
            [call[:2] for call in projector.calls],
            [("sharp", "10"), ("sharp", "?"), ("pow", "?")],
        )

    async def test_reconnects_open_once(self):
        projector = BenQProjector(Mock())
        opened = []

        async def open_connection():
            opened.append(True)
            await asyncio.sleep(0)
            projector.connection.is_open.return_value = True
            return True

        projector.connection.is_open.return_value = False
        projector.connection.open = open_connection
        await asyncio.gather(projector._connect(), projector._connect())
        self.assertEqual(len(opened), 1)

    async def test_connection_error(self):
        projector = FakeProjector([BenQConnectionError(), None, None, None])
        projector.connection.close = AsyncMock()
        projector._polled_values["sharp"] = "7"
        self.assertIsNone(await projector.set_value("sharp", 10))
        projector.connection.close.assert_awaited()
        self.assertEqual(projector._polled_values, {})

    async def test_refused_write_is_not_retried(self):
        projector = FakeProjector([BenQBlockedItemError(), "7"])
        self.assertEqual(await projector.set_value("sharp", 10), 7)
        self.assertEqual(len(projector.calls), 2)

    async def test_queued_write_is_not_dropped(self):
        projector = FakeProjector(["0", "0", "0", "0", "5", "5"])
        with patch("benqprojector._SET_VALUE_LOCK_TIMEOUT", 0.01):
            results = await asyncio.gather(
                projector.set_value("hkeystone", -3), projector.set_value("sharp", 5)
            )
        self.assertEqual(results, [0, 5])

    async def test_lock_timeout(self):
        projector = FakeProjector([])
        self.assertEqual(projector._connection_lock_timeout, 7)
        projector.value_ranges = {}
        self.assertEqual(projector._connection_lock_timeout, 1)

    async def test_listeners_get_the_confirmed_value(self):
        projector = FakeProjector(["10", "10"])
        projector._polled_values["sharp"] = "7"
        received = []
        projector.add_listener(lambda command, data: received.append((command, data)))
        await projector.set_value("sharp", 10)
        self.assertEqual(received, [("sharp", "10")])
        self.assertEqual(projector._polled_values, {"sharp": "10"})

    async def test_silent_write_times_out_and_reads_back(self):
        projector = SilentProjector()
        with patch("benqprojector._SET_VALUE_RESPONSE_TIMEOUT", 0.05):
            self.assertEqual(await projector.set_value("hkeystone", -3), -3)
        self.assertFalse(projector.busy())
        sent = projector.connection.sent
        self.assertEqual(sent[-2:], [b"\r", b"*hkeystone=?#\r"])
        self.assertLess(sent.index(b"*hkeystone=-3#\r"), len(sent) - 2)

    async def test_needs_a_prompt(self):
        for has_prompt in (False, None):
            with self.subTest(has_prompt=has_prompt):
                projector = FakeProjector([])
                projector.has_prompt = has_prompt
                self.assertFalse(projector.supports_absolute_value("sharp"))
                self.assertIsNone(await projector.set_value("sharp", 10))
                self.assertEqual(projector.calls, [])

    async def test_supports_commands_with_a_range(self):
        projector = FakeProjector([])
        self.assertTrue(projector.supports_absolute_value("sharp"))
        self.assertFalse(projector.supports_absolute_value("bri"))


if __name__ == "__main__":
    unittest.main()
