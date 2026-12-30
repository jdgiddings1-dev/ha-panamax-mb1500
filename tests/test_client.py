import asyncio

import pytest

from custom_components.panamax_mb1500 import client as client_module
from custom_components.panamax_mb1500.client import (
    STATUS_QUERIES,
    PanamaxClient,
    PanamaxError,
    parse_line,
)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("$WATTS=0069", ("WATTS", "0069")),
        ("$BANK 1 = ON", ("BANK1", "ON")),
        ("$OUTLET3 = OFF", ("BANK3", "OFF")),
        ("$PWR = LOST POWER", ("PWR", "LOST POWER")),
        ("$VOLTS-IN = 121", ("VOLTS_IN", "121")),
        ("$LOWBAT", ("LOWBAT", "ON")),
        ("$INVALID_PARAMETER", None),
        ("$PANAMAX", None),
        ("noise", None),
    ],
)
def test_parse(line, expected):
    assert parse_line(line) == expected


async def test_update_and_lost_replies(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.drop = 2
    await client.update()
    assert client.values["WATTS"] == "0072" and client.values["BANK4"] == "ON"
    assert ups.received.count("?POWERSTAT") == 3
    await client.close()


async def test_out_of_order_reply_is_not_mistaken(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    real = ups.reply
    ups.reply = lambda m: (ups.push("LOAD=007"), real(m))
    assert await client.query("?POWERSTAT", STATUS_QUERIES["?POWERSTAT"])
    assert client.values == {"LOAD": "007", "PWR": "NORMAL"}
    await client.close()


async def test_reconnects(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    await client.update()
    ups.hang_up()
    await client.update()
    assert client.connected
    await client.close()


async def test_silent_ups_raises(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.reply = lambda m: None
    with pytest.raises(PanamaxError):
        await client.update()
    assert not client.connected


async def test_ignored_command_raises(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.obey = False
    with pytest.raises(PanamaxError, match="BANK2 is 'ON'"):
        await client.set_bank(2, False)
    await client.close()


async def test_nothing_is_sent_to_a_silent_ups(ups):
    """An old value that happens to match does not count as success either."""
    client = PanamaxClient("127.0.0.1", ups.port)
    await client.update()
    assert client.values["BANK1"] == "ON"
    ups.answers = False
    ups.received.clear()
    for action in (client.set_bank(1, True), client.cycle_bank(1, 10)):
        with pytest.raises(PanamaxError, match="the UPS did not answer"):
            await action
    assert set(ups.received) == {"?POWERSTAT"}
    await client.close()


async def test_unconfirmed_command_raises(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    await client.update()
    ups.confirms = False
    ups.special = {"?OUTLETSTAT": []}
    with pytest.raises(PanamaxError, match="did not confirm"):
        await client.set_bank(1, True)
    assert ups.received.count("!SWITCH 1 ON") == 1
    await client.close()


async def test_answer_confirms_without_reading_back(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    await client.set_setting("BRIGHTNESS", "075")
    assert ups.received == ["?POWERSTAT", "!SET_BRIGHT 075"]
    assert client.values["BRIGHTNESS"] == "075"
    await client.close()


async def test_lost_answer_is_read_back(ups):
    """The command worked, so it is not sent again."""
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.confirms = False
    await client.set_setting("AVR", "SENSITIVE")
    assert ups.received.count("!SET_AVR SENSITIVE") == 1
    assert client.values["AVR"] == "SENSITIVE"
    await client.close()


async def test_lost_command_is_repeated(ups):
    """But only after the UPS has shown that nothing changed."""
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.lose = {"!SET_BRIGHT": 2}
    await client.set_setting("BRIGHTNESS", "050")
    sent = [m for m in ups.received if m != "?POWERSTAT"]
    assert sent == [
        "!SET_BRIGHT 050",
        "?LIST_CONFIG",
        "!SET_BRIGHT 050",
        "?LIST_CONFIG",
        "!SET_BRIGHT 050",
    ]
    assert ups.config["BRIGHTNESS"] == "050"
    await client.close()


@pytest.mark.parametrize("confirms", [True, False])
@pytest.mark.parametrize("lost", ["#CYCLE", "?OUTLETSTAT", "nothing"])
async def test_power_cycle_is_never_sent_twice(ups, lost, confirms):
    """That would cut the power twice."""
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.lose, ups.confirms = {lost: 99}, confirms
    works = lost == "nothing" or (lost == "?OUTLETSTAT" and confirms)
    if works:
        await client.cycle_bank(2, 10)
    else:
        with pytest.raises(PanamaxError, match="#CYCLE 2:10"):
            await client.cycle_bank(2, 10)
    assert ups.received.count("#CYCLE 2:10") == 1
    await client.close()


async def test_ignored_power_cycle_raises(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.obey = False
    with pytest.raises(PanamaxError, match="BANK2 is 'ON'"):
        await client.cycle_bank(2, 10)
    assert ups.received.count("#CYCLE 2:10") == 1
    await client.close()


async def test_noise_is_ignored(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.special = {"?LOADSTAT": ["INVALID_PARAMETER", "", "LOAD=007"]}
    await client.update()
    assert client.values["LOAD"] == "007"
    assert "INVALID_PARAMETER" not in client.values
    await client.close()


async def test_closed_client_stays_closed(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    await client.update()
    await client.close()
    with pytest.raises(PanamaxError, match="closed"):
        await client.update()
    await ups.wait_for_connections(0)


async def test_endless_other_traffic_does_not_block(ups, monkeypatch):
    """Not while waiting for an answer, nor while waiting for a quiet moment to send."""
    monkeypatch.setattr(client_module, "SETTLE", 0.05)
    monkeypatch.setattr(client_module, "LONGEST_REPLY", 0.2)
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.special = {"?BATTERYSTAT": []}

    async def chatter():
        while True:
            ups.push("LOAD=007")
            await asyncio.sleep(0.02)

    task = asyncio.create_task(chatter())
    try:
        async with asyncio.timeout(5):
            assert not await client.query("?BATTERYSTAT", frozenset({"BATTERY"}))
            await client.update()
    finally:
        task.cancel()
    assert client.values["WATTS"] == "0072"
    assert "BATTERY" not in client.values
    await client.close()
