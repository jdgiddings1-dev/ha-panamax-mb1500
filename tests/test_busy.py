"""A UPS that is busy answering its own network card, with the real waiting times.

This is how a real MB1500 (firmware AO13A5, card V1.3.059.026) was seen to behave:
- a message sent the moment a reply ends is lost
- a message sent shortly after a reply gets through
- out of the blue, only a short status query sometimes gets through
- instead of an answer, a reply meant for the card may show up
"""

import asyncio
import time

import pytest

from custom_components.panamax_mb1500 import client as client_module
from custom_components.panamax_mb1500.client import (
    CONFIG_KEYS,
    CONFIG_QUERY,
    PanamaxClient,
)

from .common import setup
from .conftest import REAL, FakeUps

TOO_SOON = 0.1
TOO_LATE = 0.6


class BusyUps(FakeUps):
    """Only listens for a short while after each reply."""

    def __init__(self):
        super().__init__()
        self.last_reply = float("-inf")
        self.lost = []
        self.out_of_the_blue = 0

    def push(self, *lines):
        super().push(*lines)
        self.last_reply = time.monotonic()

    def reply(self, msg):
        since_reply = time.monotonic() - self.last_reply
        heard = TOO_SOON < since_reply < TOO_LATE
        if since_reply >= TOO_LATE and msg == "?POWERSTAT":
            self.out_of_the_blue += 1
            heard = self.out_of_the_blue % 2 == 0
        if heard:
            super().reply(msg)
        else:
            self.lost.append(msg)
            self.push("VOLTS_IN=121", "VOLTS_OUT=119")

    async def become_busy(self):
        """Wait until nothing but luck gets a message through."""
        await asyncio.sleep(TOO_LATE + 0.1)
        self.received.clear()
        self.lost.clear()


@pytest.fixture
async def busy_ups(monkeypatch):
    for name, value in REAL.items():
        monkeypatch.setattr(client_module, name, value)
    fake = BusyUps()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture
async def client(busy_ups):
    client = PanamaxClient("127.0.0.1", busy_ups.port)
    await client.update()
    await busy_ups.become_busy()
    yield client
    await client.close()


async def test_simulator_loses_badly_timed_messages(busy_ups, client):
    """Otherwise the tests below would prove nothing."""
    client._writer.write(b"!SET_BRIGHT 050\r")  # out of the blue
    await asyncio.sleep(0.05)
    client._writer.write(b"!SET_BRIGHT 075\r")  # too soon after the card's reply
    await asyncio.sleep(0.05)
    assert busy_ups.lost == ["!SET_BRIGHT 050", "!SET_BRIGHT 075"]
    assert busy_ups.config["BRIGHTNESS"] == "100"


async def test_reading_everything(busy_ups, client):
    """Once the first status query gets through, nothing else is lost."""
    client.values.clear()
    await client.update()
    assert await client.query(CONFIG_QUERY, CONFIG_KEYS)
    assert set(busy_ups.lost) <= {"?POWERSTAT"}
    assert client.values["WATTS"] == "0072"
    assert client.values["BANK4"] == "ON"
    assert client.values["SLEEP_MODE"] == "OFF"


@pytest.mark.parametrize(
    ("action", "message"),
    [
        (lambda c: c.set_setting("BRIGHTNESS", "050"), "!SET_BRIGHT 050"),
        (lambda c: c.set_cutoff(3, 50), "!SET_BATTHRESH 3 50"),
        (lambda c: c.set_bank(4, False), "!SWITCH 4 OFF"),
        (lambda c: c.cycle_bank(4, 10), "#CYCLE 4:10"),
    ],
)
async def test_command_gets_through_the_first_time(busy_ups, client, action, message):
    await action(client)
    assert busy_ups.received.count(message) == 1
    assert message not in busy_ups.lost


async def test_in_home_assistant(hass, busy_ups):
    entry = await setup(hass, busy_ups)
    states = {s.entity_id: s.state for s in hass.states.async_all()}
    assert states
    assert not {"unknown", "unavailable"} & set(states.values())

    await busy_ups.become_busy()
    brightness = "number.panamax_mb1500_display_brightness"
    await hass.services.async_call(
        "number", "set_value", {"entity_id": brightness, "value": 25}, blocking=True
    )
    assert hass.states.get(brightness).state == "25"

    await busy_ups.become_busy()
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.last_update_success
    await hass.config_entries.async_unload(entry.entry_id)
