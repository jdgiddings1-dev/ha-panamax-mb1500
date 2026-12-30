"""The automation examples work as they are, and links between the pages are right."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from .common import setup

ROOT = Path(__file__).parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
AUTOMATIONS = (ROOT / "docs" / "automations.md").read_text(encoding="utf-8")
EXAMPLES = [
    yaml.safe_load(block)
    for block in re.findall(r"```yaml\n(.*?)```", AUTOMATIONS, re.DOTALL)
]
# The README also appears in HACS, so its links have to be complete.
REPOSITORY = "https://github.com/jdgiddings1-dev/ha-panamax-mb1500/blob/main/"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_links_between_pages(page):
    for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
        if link.startswith(REPOSITORY):
            assert (ROOT / link.removeprefix(REPOSITORY)).is_file(), link
        else:
            assert link.startswith("https://"), link


def test_every_page_is_linked_from_the_readme():
    readme = PAGES[0].read_text(encoding="utf-8")
    assert len(PAGES) == 4
    for page in PAGES[1:]:
        assert f"{REPOSITORY}docs/{page.name}" in readme


@pytest.fixture
async def running(hass, ups):
    """The integration with all examples as automations."""
    messages = async_mock_service(hass, "notify", "mobile_app_your_phone")
    entry = await setup(hass, ups)
    assert await async_setup_component(hass, "automation", {"automation": EXAMPLES})
    await hass.async_block_till_done()

    async def update():
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()

    yield messages, update
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "all"}, blocking=True
    )


def titles(messages):
    return [call.data["title"] for call in messages]


async def test_examples_are_valid(hass, running):
    automations = hass.states.async_all("automation")
    assert len(EXAMPLES) == 3
    assert [s.state for s in automations] == ["on"] * 3


def test_entity_ids_are_the_default_ones(hass):
    used = set(re.findall(r"\b\w+\.panamax_mb1500_\w+", AUTOMATIONS))
    assert used == {
        "binary_sensor.panamax_mb1500_on_battery",
        "number.panamax_mb1500_display_brightness",
        "sensor.panamax_mb1500_battery",
    }


async def test_outage_messages(hass, ups, running):
    messages, update = running
    assert hass.states.get("sensor.panamax_mb1500_battery").state == "100"

    ups.pwr, ups.battery = "LOST POWER", 97
    await update()
    assert titles(messages) == ["Power is out"]

    ups.battery = 49
    await update()
    assert titles(messages)[1:] == ["UPS battery below 50%"]

    ups.pwr = "NORMAL"
    await update()
    assert titles(messages)[2:] == ["Power is back"]
    assert messages[2].data["message"] == "The UPS battery is at 49%."


async def test_no_message_when_the_battery_is_low_on_normal_power(ups, running):
    messages, update = running
    ups.battery = 30
    await update()
    assert messages == []


async def test_display_dims_at_night(hass, ups, running):
    now = dt_util.now()
    moments = []
    for hour, brightness in ((22, "025"), (7, "100")):
        moment = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        moments.append((moment + timedelta(days=moment <= now), brightness))

    ups.config["BRIGHTNESS"] = "050"
    for moment, brightness in sorted(moments):
        async_fire_time_changed(hass, moment)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert ups.config["BRIGHTNESS"] == brightness
