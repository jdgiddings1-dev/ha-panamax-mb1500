"""Every path through the config flow, against a simulated UPS and card page."""

import aiohttp
import pytest
from homeassistant.config_entries import (
    SOURCE_DHCP,
    SOURCE_IGNORE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.loader import async_get_dhcp
from pytest_homeassistant.common import MockConfigEntry

from custom_components.panamax_mb1500 import config_flow

DOMAIN = "panamax_mb1500"
HOST = "127.0.0.1"
SERIAL = "1234567890-1234"
# The relevant part of the card's real home page.
CARD_PAGE = """
<tr>
<th align=right>Serial number:</th>
<th align=left><input name=r value="1234567890-1234" disabled></th>
</tr>
<tr>
<th align=right>IP Card Software Version:</th>
<th align=left><input name=r value="V1.3.059.026" disabled></th>
</tr>
<tr>
<th align=right>MB1500 Software Version:</th>
<th align=left><input name=r value="AO13A5" disabled></th>
</tr>
"""
LAN_PAGE = """
<tr><td >MAC address</td>
<td colspan="4" align="left">
<input disabled value="00-00-5E-00-53-01" name="c" size="17" maxLength="17"></td>
</tr>
"""
MAC = "00:00:5e:00:53:01"


@pytest.fixture(autouse=True)
def card_page(aioclient_mock):
    """Serve the card's web pages."""
    serve(aioclient_mock, text=CARD_PAGE)
    return aioclient_mock


def serve(card_page, lan=None, **response):
    """Replace what the card's web pages answer."""
    card_page.clear_requests()
    card_page.get(f"http://{HOST}/", **response)
    card_page.get(f"http://{HOST}/1Lan.htm", **(lan or {"text": LAN_PAGE}))


def break_telnet(ups, card_page):
    """Return a port where nothing listens."""
    return 1


def break_reply(ups, card_page):
    ups.answers = False


def break_page(ups, card_page):
    serve(card_page, exc=aiohttp.ClientError)


def break_page_timeout(ups, card_page):
    serve(card_page, exc=TimeoutError)


def break_serial(ups, card_page):
    serve(card_page, text="<html>Some other device</html>")


FAILURES = pytest.mark.parametrize(
    ("fail", "error"),
    [
        (break_telnet, "cannot_connect"),
        (break_reply, "no_answer"),
        (break_page, "cannot_connect"),
        (break_page_timeout, "cannot_connect"),
        (break_serial, "no_serial"),
    ],
)


def known_entry(hass, unique_id=SERIAL):
    """Add an entry that still has an old address."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Panamax MB1500",
        unique_id=unique_id,
        data={"host": "192.0.2.1", "port": 23},
    )
    entry.add_to_hass(hass)
    return entry


async def start_user_flow(hass):
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "user"
    assert flow["errors"] == {}
    return flow


async def submit(hass, flow, port):
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": HOST, "port": port}
    )
    await hass.async_block_till_done()
    return result


async def fail_then_fix(hass, ups, card_page, flow, fail, error):
    """Submit while something is broken, then again after it is fixed."""
    bad_port = fail(ups, card_page)
    result = await submit(hass, flow, bad_port or ups.port)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    ups.answers = True
    serve(card_page, text=CARD_PAGE)
    return await submit(hass, flow, ups.port)


async def test_user_flow(hass, ups):
    result = await submit(hass, await start_user_flow(hass), ups.port)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Panamax MB1500"
    assert result["result"].unique_id == SERIAL
    assert result["data"] == {
        "host": HOST,
        "port": ups.port,
        "card_version": "V1.3.059.026",
        "ups_version": "AO13A5",
        "mac": MAC,
    }


@FAILURES
async def test_user_flow_recovers(hass, ups, card_page, fail, error):
    flow = await start_user_flow(hass)
    result = await fail_then_fix(hass, ups, card_page, flow, fail, error)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == SERIAL


async def test_same_ups_twice(hass, ups):
    """A known UPS is not added again, but its new address is saved."""
    entry = known_entry(hass)
    result = await submit(hass, await start_user_flow(hass), ups.port)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert (entry.data["host"], entry.data["port"]) == (HOST, ups.port)


async def test_reconfigure(hass, ups):
    entry = known_entry(hass)
    flow = await entry.start_reconfigure_flow(hass)
    assert flow["step_id"] == "reconfigure"
    result = await submit(hass, flow, ups.port)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert (entry.data["host"], entry.data["port"]) == (HOST, ups.port)


@FAILURES
async def test_reconfigure_recovers(hass, ups, card_page, fail, error):
    entry = known_entry(hass)
    flow = await entry.start_reconfigure_flow(hass)
    result = await fail_then_fix(hass, ups, card_page, flow, fail, error)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["host"] == HOST


async def test_reconfigure_other_ups(hass, ups):
    """The entry can't be pointed at a different UPS."""
    entry = known_entry(hass, unique_id="another-ups")
    result = await submit(hass, await entry.start_reconfigure_flow(hass), ups.port)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert entry.data == {"host": "192.0.2.1", "port": 23}


@pytest.mark.parametrize(
    "lan",
    [{"exc": aiohttp.ClientError}, {"exc": TimeoutError}, {"text": "<html></html>"}],
)
async def test_setup_works_without_mac_address(hass, ups, card_page, lan):
    serve(card_page, lan=lan, text=CARD_PAGE)
    result = await submit(hass, await start_user_flow(hass), ups.port)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "mac" not in result["data"]


async def test_mac_address_is_added_to_an_older_entry(hass, ups):
    entry = known_entry(hass)
    data = {"host": HOST, "port": ups.port, "ups_version": "OLD"}
    hass.config_entries.async_update_entry(entry, data=data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.data == {
        "host": HOST,
        "port": ups.port,
        "mac": MAC,
        "ups_version": "AO13A5",
        "card_version": "V1.3.059.026",
    }
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, MAC)}
    assert device.sw_version == "AO13A5"
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    "response",
    [
        {"exc": aiohttp.ClientError},
        {"text": CARD_PAGE.replace("1234567890-1234", "another-ups")},
        {"text": CARD_PAGE, "lan": {"exc": TimeoutError}},
    ],
)
async def test_older_entry_is_left_alone_when_unsure(hass, ups, card_page, response):
    """It keeps working, and never gets the details of another UPS."""
    serve(card_page, **response)
    entry = known_entry(hass)
    data = {"host": HOST, "port": ups.port}
    hass.config_entries.async_update_entry(entry, data=data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.data == data
    assert entry.state is ConfigEntryState.LOADED


@pytest.fixture
def discovery(monkeypatch, ups):
    """Try as often as usual, but without the pauses, and on the simulated port."""
    tries = len(config_flow.DISCOVERY_PAUSES)
    monkeypatch.setattr(config_flow, "DISCOVERY_PAUSES", (0,) * tries)
    monkeypatch.setattr(config_flow, "DEFAULT_PORT", ups.port)
    return tries


async def discover(hass, ip=HOST):
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_DHCP},
        data=DhcpServiceInfo(ip=ip, hostname="", macaddress=MAC.replace(":", "")),
    )
    await hass.async_block_till_done()
    return result


async def confirm(hass, flow):
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    return result


async def test_what_is_discovered(hass, enable_custom_integrations):
    """Panamax's MAC addresses, and every UPS that is already set up."""
    assert [m for m in await async_get_dhcp(hass) if m["domain"] == DOMAIN] == [
        {"domain": DOMAIN, "macaddress": "1065A3*"},
        {"domain": DOMAIN, "registered_devices": True},
    ]


async def test_discovery(hass, ups, discovery):
    flow = await discover(hass)
    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "discovery_confirm"
    assert flow["description_placeholders"] == {"host": HOST}
    assert ups.received == []  # the UPS itself is left alone until it's confirmed

    result = await confirm(hass, flow)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == SERIAL
    assert result["data"] == {
        "host": HOST,
        "port": ups.port,
        "card_version": "V1.3.059.026",
        "ups_version": "AO13A5",
        "mac": MAC,
    }
    assert all(message.startswith("?") for message in ups.received)


async def test_discovery_recovers(hass, ups, discovery):
    flow = await discover(hass)
    ups.answers = False
    result = await confirm(hass, flow)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["errors"] == {"base": "no_answer"}

    ups.answers = True
    result = await confirm(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "page",
    ["<html>Something else</html>", CARD_PAGE.replace("MB1500", "M4315")],
)
async def test_other_products_are_not_offered(hass, card_page, discovery, page):
    serve(card_page, text=page)
    result = await discover(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_supported"


@pytest.mark.parametrize("error", [aiohttp.ClientError, TimeoutError])
async def test_discovery_waits_for_a_starting_card(hass, monkeypatch, discovery, error):
    """Home Assistant reports an address once, before the web page works."""
    read, tries = config_flow.async_read_card_info, []

    async def starting(*args):
        tries.append(args)
        if len(tries) < discovery:
            raise error
        return await read(*args)

    monkeypatch.setattr(config_flow, "async_read_card_info", starting)
    assert (await discover(hass))["step_id"] == "discovery_confirm"
    assert len(tries) == discovery


async def test_discovery_gives_up(hass, card_page, discovery):
    serve(card_page, exc=aiohttp.ClientError)
    result = await discover(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"
    assert card_page.call_count == discovery


@pytest.mark.parametrize("known_mac", [{"mac": MAC}, {}])
async def test_known_ups_is_followed(hass, ups, discovery, known_mac):
    """It works again at the new address, and keeps its port."""
    entry = known_entry(hass)
    data = {"host": "127.0.0.2", "port": ups.port, **known_mac}
    hass.config_entries.async_update_entry(entry, data=data)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    result = await discover(hass)
    assert result["reason"] == "already_configured"
    assert (entry.data["host"], entry.data["port"]) == (HOST, ups.port)
    assert entry.state is ConfigEntryState.LOADED


async def test_same_address_is_not_checked_again(hass, ups, card_page, discovery):
    entry = known_entry(hass)
    data = {"host": HOST, "port": ups.port, "mac": MAC}
    hass.config_entries.async_update_entry(entry, data=data)

    result = await discover(hass)
    assert result["reason"] == "already_configured"
    assert card_page.call_count == 0
    assert ups.received == []


async def test_host_name_is_kept(hass, discovery):
    entry = known_entry(hass)
    data = {"host": "ups.example", "port": 23, "mac": MAC}
    hass.config_entries.async_update_entry(entry, data=data)

    result = await discover(hass)
    assert result["reason"] == "already_configured"
    assert entry.data == data


async def test_another_ups_is_never_followed(hass, discovery):
    """The serial number decides, not the MAC address."""
    entry = known_entry(hass, unique_id="another-ups")
    data = {"host": "192.0.2.1", "port": 23, "mac": MAC}
    hass.config_entries.async_update_entry(entry, data=data)

    result = await discover(hass)
    assert result["step_id"] == "discovery_confirm"
    assert entry.data == data


async def test_add_by_hand_while_discovered(hass, ups, discovery):
    await discover(hass)
    result = await submit(hass, await start_user_flow(hass), ups.port)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert hass.config_entries.flow.async_progress() == []


async def test_ignored_ups_stays_ignored(hass, discovery):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SERIAL, source=SOURCE_IGNORE)
    entry.add_to_hass(hass)
    result = await discover(hass)
    assert result["reason"] == "already_configured"
    assert entry.data == {}
