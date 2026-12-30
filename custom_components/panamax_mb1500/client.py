"""Telnet client for the Panamax MB1500 with a BlueBOLT-CV1 card.

The card shares one serial line to the UPS between telnet users and its own
cloud polling, so replies can arrive late, out of order, or not at all. Every
reply names its value ("$WATTS=0069"), so replies are matched by name, never by
position, and a query is repeated until the values it should produce arrive.

A message is lost when the UPS is busy answering the card. Right after a reply the
line is free, so messages are sent then: measured on a real UPS, that makes the
difference between losing nearly every long reply and getting most of them.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from collections.abc import Callable

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 23
CONNECT_TIMEOUT = 8
# Replies start within about 0.5 s and their lines come about 0.1 s apart.
REPLY_TIMEOUT = 1.2
# Other traffic can come in between, but an answer never takes longer than this.
LONGEST_REPLY = 5.0
ATTEMPTS = 3
# The UPS answers a command with the new value, normally within 0.5 s.
ACT_TIME = 1.2
# The card drops a message sent right on the heels of a reply.
SETTLE = 0.15
# How long after a reply the line still counts as free.
FREE_FOR = 0.5

# Query -> the values that show it was answered.
STATUS_QUERIES: dict[str, frozenset[str]] = {
    "?POWERSTAT": frozenset({"PWR"}),
    "?POWER": frozenset({"VOLTS_IN", "VOLTS_OUT", "WATTS"}),
    "?OUTLETSTAT": frozenset({"BANK1", "BANK2", "BANK3", "BANK4"}),
    "?LOADSTAT": frozenset({"LOAD"}),
    "?BATTERYSTAT": frozenset({"BATTERY"}),
}
CONFIG_QUERY = "?LIST_CONFIG"
# Reported name of a setting -> the command that changes it. None affects the outlets.
SETTINGS = {
    "AVR": "!SET_AVR",
    "BRIGHTNESS": "!SET_BRIGHT",
    "BUZZER": "!SET_BUZZER",
    "SCROLL_MODE": "!SET_SCROLLMODE",
    "SLEEP_MODE": "!SET_SLEEPMODE",
}
CONFIG_KEYS = frozenset({*SETTINGS, "BTHRESH3", "BTHRESH4"})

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


def to_number(value: str | None) -> float | None:
    """Turn "0072" into 72 and "00.6" into 0.6; None if it is not a number."""
    try:
        number = float((value or "").rstrip("%"))
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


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
        # The latest messages in both directions, for diagnostics.
        self.traffic: deque[tuple[float, str]] = deque(maxlen=200)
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
        self.traffic.append((self._last_line, f"< {line}"))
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
        give_up = time.monotonic() + LONGEST_REPLY
        while (now := time.monotonic()) < min(self._last_line + SETTLE, give_up):
            await asyncio.sleep(min(self._last_line + SETTLE, give_up) - now)
        _LOGGER.debug("Sending %s", message)
        self.traffic.append((time.monotonic(), f"> {message}"))
        try:
            self._writer.write(message.encode("ascii") + b"\r")
            await self._writer.drain()
        except OSError as err:
            raise PanamaxError(f"send failed: {err!r}") from err

    async def _wait_for_free_line(self) -> bool:
        """Get a short reply first, unless one has just arrived."""
        if time.monotonic() - self._last_line <= FREE_FOR:
            return True
        since = time.monotonic()
        await self._send("?POWERSTAT")
        return await self._wait_for(STATUS_QUERIES["?POWERSTAT"], since)

    async def _wait_for(self, keys: frozenset[str], since: float) -> bool:
        """Wait until every key has been reported after `since`."""
        try:
            async with asyncio.timeout(LONGEST_REPLY):
                while not all(self.updated.get(k, 0) >= since for k in keys):
                    if not self.connected:
                        return False
                    self._news.clear()
                    async with asyncio.timeout(REPLY_TIMEOUT):
                        await self._news.wait()
        except TimeoutError:
            return False
        return True

    async def query(self, message: str, keys: frozenset[str]) -> bool:
        """Send a "?" query until its values arrive. False if they never do."""
        async with self._lock:
            return await self._query(message, keys)

    async def _query(self, message: str, keys: frozenset[str]) -> bool:
        await self.connect()
        since = time.monotonic()
        for _ in range(ATTEMPTS):
            free = message == "?POWERSTAT" or await self._wait_for_free_line()
            await self._send(message)
            if await self._wait_for(keys, since):
                return True
            if not self.connected:
                raise PanamaxError("the UPS closed the connection")
            if not free and self._last_line < since:
                break  # two messages, and nothing at all came back
        return False

    async def update(self) -> None:
        """Refresh all status values, reconnecting once if that fails."""
        try:
            await self._update_once()
        except PanamaxError as err:
            _LOGGER.debug("Update failed, reconnecting: %s", err)
            await self._update_once()

    async def _update_once(self) -> None:
        start = time.monotonic()
        silent = 0
        try:
            for message, keys in STATUS_QUERIES.items():
                await self.query(message, keys)
                silent += self._last_line < start
                if silent == 2:
                    raise PanamaxError("connected, but the UPS did not answer")
        except PanamaxError:
            await self._disconnect()
            raise

    async def update_config(self) -> bool:
        return await self.query(CONFIG_QUERY, CONFIG_KEYS)

    async def _command(
        self, message: str, check: str, key: str, expected: str, *, repeat: bool
    ) -> None:
        """Send a command and make sure it worked.

        With `repeat`, a command that got lost is sent again, but only after the UPS
        has shown that nothing changed. Leave it off when doing it twice would harm.
        """
        async with self._lock:
            # Nothing is sent unless the UPS is known to be listening.
            if not await self._query("?POWERSTAT", STATUS_QUERIES["?POWERSTAT"]):
                raise PanamaxError("the UPS did not answer")
            for _ in range(ATTEMPTS if repeat else 1):
                await self._wait_for_free_line()
                since = time.monotonic()
                await self._send(message)
                if await self._wait_for_value(key, expected, since):
                    return
                if not await self._query(check, frozenset({key})):
                    raise PanamaxError(
                        f"sent {message!r}, but the UPS did not confirm it"
                    )
                if self._is(key, expected):
                    return
            raise PanamaxError(
                f"sent {message!r}, but {key} is {self.values.get(key)!r}"
            )

    async def _wait_for_value(self, key: str, expected: str, since: float) -> bool:
        """Wait for the UPS to report the expected value after `since`."""
        try:
            async with asyncio.timeout(ACT_TIME):
                while self.connected:
                    if self.updated.get(key, 0) >= since and self._is(key, expected):
                        return True
                    self._news.clear()
                    await self._news.wait()
        except TimeoutError:
            pass
        return False

    def _is(self, key: str, expected: str) -> bool:
        value = self.values.get(key)
        # Numbers may be padded: "50" is reported as "050".
        number = to_number(value)
        return value == expected or (
            number is not None and number == to_number(expected)
        )

    async def set_bank(self, bank: int, on: bool) -> None:
        state = "ON" if on else "OFF"
        await self._command(
            f"!SWITCH {bank} {state}",
            "?OUTLETSTAT",
            f"BANK{bank}",
            state,
            repeat=True,
        )

    async def set_setting(self, key: str, value: str) -> None:
        """Change one of SETTINGS."""
        await self._command(
            f"{SETTINGS[key]} {value}", CONFIG_QUERY, key, value, repeat=True
        )

    async def set_cutoff(self, bank: int, level: int) -> None:
        """Set the battery level at which bank 3 or 4 turns off."""
        await self._command(
            f"!SET_BATTHRESH {bank} {level}",
            CONFIG_QUERY,
            f"BTHRESH{bank}",
            str(level),
            repeat=True,
        )

    async def cycle_bank(self, bank: int, delay: int) -> None:
        """Turn a bank off, then on again after `delay` seconds (done by the card)."""
        await self._command(
            f"#CYCLE {bank}:{delay}",
            "?OUTLETSTAT",
            f"BANK{bank}",
            "OFF",
            repeat=False,
        )
