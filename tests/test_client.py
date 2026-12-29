import pytest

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


async def test_refused_command_raises(ups):
    client = PanamaxClient("127.0.0.1", ups.port)
    ups.obey = False
    with pytest.raises(PanamaxError):
        await client.set_bank(2, False)
    assert ups.received.count("!SWITCH 2 OFF") == 1
    await client.close()


async def test_unconfirmed_command_raises(ups):
    """An old value that happens to match does not count as a confirmation."""
    client = PanamaxClient("127.0.0.1", ups.port)
    await client.update()
    assert client.values["BANK1"] == "ON"
    ups.answers = False
    with pytest.raises(PanamaxError, match="did not confirm"):
        await client.set_bank(1, True)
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
