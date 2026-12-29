import asyncio

import pytest

from custom_components.panamax_mb1500 import client


@pytest.fixture(autouse=True)
def _fast(socket_enabled, monkeypatch):
    monkeypatch.setattr(client, "REPLY_TIMEOUT", 0.2)
    monkeypatch.setattr(client, "SETTLE", 0.01)
    monkeypatch.setattr(client, "ACT_TIME", 0.05)


class FakeUps:
    """Simulated MB1500 that can lose replies, hang up, and fail."""

    def __init__(self):
        self.banks = {n: "ON" for n in range(1, 5)}
        self.pwr, self.buzzer = "NORMAL", "ON"
        self.received, self.writers = [], []
        self.drop = 0  # number of queries to swallow
        self.obey = True
        self.answers = True
        self.special = {}  # query -> lines to answer instead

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
            self.push("BATTERY=100")
        elif msg == "?LIST_CONFIG":
            self.push("BTHRESH3=100", f"BUZZER={self.buzzer}", "AVR=STANDARD")
        elif msg.startswith("!SWITCH") and self.obey:
            _, bank, state = msg.split()
            self.banks[int(bank)] = state
            self.push(f"BANK {bank} = {state}")
        elif msg.startswith("#CYCLE") and self.obey:
            bank = int(msg.split()[1].partition(":")[0])
            self.banks[bank] = "OFF"
            self.push(f"OUTLET{bank} = OFF")
        elif msg.startswith("!SET_BUZZER"):
            self.buzzer = msg.split()[1]


@pytest.fixture
async def ups():
    fake = FakeUps()
    await fake.start()
    yield fake
    await fake.stop()
