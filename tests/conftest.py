import asyncio

import pytest

from custom_components.panamax_mb1500 import client

# The other tests don't depend on timing, so they run with short waits.
FAST = {
    "REPLY_TIMEOUT": 0.2,
    "LONGEST_REPLY": 0.5,
    "SETTLE": 0.01,
    "ACT_TIME": 0.05,
}
REAL = {name: getattr(client, name) for name in FAST}


@pytest.fixture(autouse=True)
def _fast(socket_enabled, monkeypatch):
    for name, value in FAST.items():
        monkeypatch.setattr(client, name, value)


@pytest.fixture(autouse=True)
def _no_warnings_about_us(caplog):
    """Fail when Home Assistant reports outdated code in this integration."""
    yield
    reports = [
        record.getMessage()
        for phase in ("setup", "call")
        for record in caplog.get_records(phase)
        if "integration 'panamax_mb1500'" in record.getMessage()
    ]
    assert not reports


class FakeUps:
    """Simulated MB1500 that can lose replies, hang up, and fail."""

    def __init__(self):
        self.banks = {n: "ON" for n in range(1, 5)}
        self.pwr, self.battery = "NORMAL", 100
        self.config = {
            "BTHRESH3": "100",
            "BTHRESH4": "040",
            "BUZZER": "ON",
            "AVR": "STANDARD",
            "FEEDBACK": "ON",
            "LINEFEED": "ON",
            "BRIGHTNESS": "100",
            "SCROLL_MODE": "OFF",
            "SLEEP_MODE": "OFF",
        }
        self.received, self.writers = [], []
        self.drop = 0  # number of queries to swallow
        self.obey = True
        self.answers = True
        self.special = {}  # query -> lines to answer instead
        self.lose = {}  # start of a message -> how many of them to lose
        self.confirms = True  # answers a command with the new value

    async def start(self):
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self):
        self.server.close()
        self.hang_up()

    def hang_up(self):
        for w in self.writers:
            w.close()
        self.writers = []

    def push(self, *lines):
        for w in self.writers:
            w.write("".join(f"${x}\r\n" for x in lines).encode())

    async def serve(self, reader, writer):
        self.writers.append(writer)
        writer.write(b"\xff\xfb\x01")
        try:
            while True:
                msg = (await reader.readuntil(b"\r")).decode().strip()
                self.received.append(msg)
                if self.drop:
                    self.drop -= 1
                    continue
                if self.answers:
                    self.reply(msg)
        except (asyncio.IncompleteReadError, OSError):
            pass
        finally:
            if writer in self.writers:
                self.writers.remove(writer)

    async def wait_for_connections(self, count):
        async with asyncio.timeout(2):
            while len(self.writers) != count:
                await asyncio.sleep(0.01)

    def reply(self, msg):
        for start, count in self.lose.items():
            if msg.startswith(start) and count:
                self.lose[start] -= 1
                return
        if msg in self.special:
            self.push(*self.special[msg])
        elif msg == "?POWERSTAT":
            self.push(f"PWR={self.pwr}")
        elif msg == "?POWER":
            self.push("VOLTS_IN=121", "VOLTS_OUT=119", "WATTS=0072", "CURRENT=00.6")
        elif msg == "?OUTLETSTAT":
            self.push(*(f"BANK{n}={s}" for n, s in self.banks.items()))
        elif msg == "?LOADSTAT":
            self.push("LOAD=007")
        elif msg == "?BATTERYSTAT":
            self.push(f"BATTERY={self.battery:03d}")
        elif msg == "?LIST_CONFIG":
            self.push(*(f"{key}={value}" for key, value in self.config.items()))
        elif msg.startswith("!SWITCH") and self.obey:
            _, bank, state = msg.split()
            self.banks[int(bank)] = state
            self.confirm(f"BANK {bank} = {state}")
        elif msg.startswith("#CYCLE") and self.obey:
            bank = int(msg.split()[1].partition(":")[0])
            self.banks[bank] = "OFF"
            self.confirm(f"OUTLET{bank} = OFF")
        elif msg.startswith("!SET_") and self.obey:
            self.change_setting(*msg.split())

    def confirm(self, line):
        if self.confirms:
            self.push(line)

    def change_setting(self, command, *args):
        """Accept only what the manual lists."""
        if command == "!SET_BATTHRESH":
            bank, level = map(int, args)
            valid = bank in (3, 4) and level in range(20, 101, 10)
            key, value = f"BTHRESH{bank}", f"{level:03d}"
        else:
            key, allowed = {
                "!SET_AVR": ("AVR", "OFF STANDARD SENSITIVE"),
                "!SET_BRIGHT": ("BRIGHTNESS", "100 075 050 025"),
                "!SET_BUZZER": ("BUZZER", "ON OFF"),
                "!SET_SCROLLMODE": ("SCROLL_MODE", "5SEC 10SEC OFF"),
                "!SET_SLEEPMODE": ("SLEEP_MODE", "30SEC 60SEC OFF"),
            }[command]
            (value,) = args
            valid = value in allowed.split()
        if valid:
            self.config[key] = value
            self.confirm(f"{key.rstrip('34')} = {value}")
        else:
            self.push("INVALID_PARAMETER")


@pytest.fixture
async def ups():
    fake = FakeUps()
    await fake.start()
    yield fake
    await fake.stop()
