"""Telnet client for the Panamax MB1500 with a BlueBOLT-CV1 card.

The card shares one serial line to the UPS between telnet users and its own
cloud polling, so replies can arrive late, out of order, or not at all. Every
reply names its value ("$WATTS=0069"), so replies are matched by name, never by
position, and a query is repeated until the values it should produce arrive.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 23
CONNECT_TIMEOUT = 8
# Replies start within about 0.5 s and their lines come about 0.1 s apart.
REPLY_TIMEOUT = 1.2
ATTEMPTS = 3
# Time for the UPS to act on a command before its state is read back.
ACT_TIME = 1.0
# The card drops a message sent right on the heels of a reply.
SETTLE = 0.15

# Query -> the values that show it was answered.
STATUS_QUERIES: dict[str, frozenset[str]] = {
    "?POWERSTAT": frozenset({"PWR"}),
    "?POWER": frozenset({"VOLTS_IN", "VOLTS_OUT", "WATTS"}),
    "?OUTLETSTAT": frozenset({"BANK1", "BANK2", "BANK3", "BANK4"}),
    "?LOADSTAT": frozenset({"LOAD"}),
    "?BATTERYSTAT": frozenset({"BATTERY"}),
}
CONFIG_QUERY = "?LIST_CONFIG"
CONFIG_KEYS = frozenset({"BUZZER"})

_LINE = re.compile(r"^\$([A-Z0-9_\- ]+?)\s*=\s*(.*)$")
_TELNET_OPTION = re.compile(rb"\xff[\xfb-\xfe].", re.DOTALL)


class PanamaxError(Exception):
    """The UPS could not be reached or did not answer."""


def parse_line(line: str) -> tuple[str, str] | None:
    """Turn "$BANK 1 = ON" into ("BANK1", "ON"); None if it is not a value."""
    line = line.strip()
    if line == "$LOWBAT":
        return "LOWBAT", "ON"
    if not (match := _LINE.match(line)):
        return None
    key = match[1].replace(" ", "").replace("-", "_")
    if re.fullmatch(r"OUTLET[1-4]", key):  # used by #CYCLE
        key = f"BANK{key[-1]}"
    return key, match[2].strip()


class PanamaxClient:
    """Holds one telnet connection and the latest value of everything reported."""

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        on_push: Callable[[str, str], None] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.values: dict[str, str] = {}
        self.updated: dict[str, float] = {}
        self._on_push = on_push
        self._reader_task: asyncio.Task[None] | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._news = asyncio.Event()
        self._last_line = 0.0
        self._closed = False

    @property
    def connected(self) -> bool:
        return self._reader_task is not None and not self._reader_task.done()

    async def connect(self) -> None:
        if self._closed:
            raise PanamaxError("the client is closed")
        if self.connected:
            return
        await self._disconnect()
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                reader, self._writer = await asyncio.open_connection(
                    self.host, self.port
                )
        except (OSError, TimeoutError) as err:
            raise PanamaxError(f"cannot connect to {self.host}: {err!r}") from err
        self._reader_task = asyncio.create_task(self._read(reader))

    async def close(self) -> None:
        """Disconnect for good, also when an update is still running."""
        self._closed = True
        await self._disconnect()

    async def _disconnect(self) -> None:
        task, self._reader_task = self._reader_task, None
        writer, self._writer = self._writer, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if writer:
            writer.close()
            try:
                async with asyncio.timeout(2):
                    await writer.wait_closed()
            except (OSError, TimeoutError):
                pass

    async def _read(self, reader: asyncio.StreamReader) -> None:
        buffer = b""
        try:
            while data := await reader.read(1024):
                buffer = _TELNET_OPTION.sub(b"", buffer + data)
                *lines, buffer = re.split(rb"[\r\n\x00]+", buffer)
                buffer = buffer[-256:]
                for raw in lines:
                    self._handle(raw.decode("ascii", "replace"))
        except OSError as err:
            _LOGGER.debug("Connection lost: %r", err)
        finally:
            self._news.set()

    def _handle(self, line: str) -> None:
        if not line:
            return
        _LOGGER.debug("Received %s", line)
        self._last_line = time.monotonic()
        if (parsed := parse_line(line)) is None:
            return
        key, value = parsed
        changed = self.values.get(key) != value
        self.values[key] = value
        self.updated[key] = time.monotonic()
        if key == "PWR" and value == "NORMAL":
            self.values.pop("LOWBAT", None)
            self.values.pop("TIME", None)
        self._news.set()
        if changed and self._on_push:
            self._on_push(key, value)

    async def _send(self, message: str) -> None:
        if not self.connected or self._writer is None:
            raise PanamaxError("not connected")
        while (wait := self._last_line + SETTLE - time.monotonic()) > 0:
            await asyncio.sleep(wait)
        _LOGGER.debug("Sending %s", message)
        try:
            self._writer.write(message.encode("ascii") + b"\r")
            await self._writer.drain()
        except OSError as err:
            raise PanamaxError(f"send failed: {err!r}") from err

    async def _wait_for(self, keys: frozenset[str], since: float) -> bool:
        """Wait until every key has been reported after `since`."""
        while not all(self.updated.get(k, 0) >= since for k in keys):
            if not self.connected:
                return False
            self._news.clear()
            try:
                async with asyncio.timeout(REPLY_TIMEOUT):
                    await self._news.wait()
            except TimeoutError:
                return False
        return True

    async def query(self, message: str, keys: frozenset[str]) -> bool:
        """Send a "?" query until its values arrive. False if they never do."""
        async with self._lock:
            await self.connect()
            since = time.monotonic()
            for _ in range(ATTEMPTS):
                await self._send(message)
                if await self._wait_for(keys, since):
                    return True
                if not self.connected:
                    raise PanamaxError("the UPS closed the connection")
        return False

    async def update(self) -> None:
        """Refresh all status values, reconnecting once if that fails."""
        try:
            await self._update_once()
        except PanamaxError as err:
            _LOGGER.debug("Update failed, reconnecting: %s", err)
            await self._update_once()

    async def _update_once(self) -> None:
        silent = 0  # queries in a row without an answer
        for message, keys in STATUS_QUERIES.items():
            try:
                silent = 0 if await self.query(message, keys) else silent + 1
            except PanamaxError:
                await self._disconnect()
                raise
            if silent == 2:
                await self._disconnect()
                raise PanamaxError("connected, but the UPS did not answer")

    async def update_config(self) -> bool:
        return await self.query(CONFIG_QUERY, CONFIG_KEYS)

    async def command(self, message: str, check: str, key: str, expected: str) -> None:
        """Send a command once, then read the state back to confirm it."""
        async with self._lock:
            await self.connect()
            await self._send(message)
            await asyncio.sleep(ACT_TIME)
        if not await self.query(check, frozenset({key})):
            raise PanamaxError(f"sent {message!r}, but the UPS did not confirm it")
        if self.values.get(key) != expected:
            raise PanamaxError(
                f"sent {message!r}, but {key} is {self.values.get(key)!r}"
            )

    async def set_bank(self, bank: int, on: bool) -> None:
        state = "ON" if on else "OFF"
        await self.command(
            f"!SWITCH {bank} {state}", "?OUTLETSTAT", f"BANK{bank}", state
        )

    async def set_buzzer(self, on: bool) -> None:
        state = "ON" if on else "OFF"
        await self.command(f"!SET_BUZZER {state}", CONFIG_QUERY, "BUZZER", state)

    async def cycle_bank(self, bank: int, delay: int) -> None:
        """Turn a bank off, then on again after `delay` seconds (done by the card)."""
        await self.command(
            f"#CYCLE {bank}:{delay}", "?OUTLETSTAT", f"BANK{bank}", "OFF"
        )
