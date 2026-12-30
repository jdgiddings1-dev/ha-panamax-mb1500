# Panamax MB1500 for Home Assistant

The Panamax MB1500 is a 1500 VA rack-mount [battery backup](https://panamax.com/battery-backups)
for home theater and network equipment, with four outlet banks that can be switched
separately. This custom integration lets Home Assistant monitor and control it over
your local network, through the BlueBOLT-CV1 card. It doesn't use the BlueBOLT cloud,
and it leaves the USB port free for a NAS or computer.

## What you need

- A Panamax MB1500 with a **BlueBOLT-CV1** network card. The RS-232 card that came
  with the UPS won't work.
- Home Assistant 2026.12 or newer, able to reach the card on ports 23 (telnet) and
  80 (web).

The Furman F1500-UPS shares its manual with the MB1500 and may work, but nobody has
tried it. If you do, please open an issue and say how it went.

## What you get

| Entity | Notes |
|---|---|
| Power, load, battery | Watts, % of capacity, % charged |
| Input voltage, output voltage, output current | |
| Power status | Normal, power lost, undervoltage, overvoltage, recovering or self-test |
| On battery, low battery | For outage automations |
| Bank 1–4 | Whether each outlet bank is on |
| Buzzer | Turns the outage alarm on or off |
| Bank 3–4 battery cutoff | The battery level at which the bank turns off in an outage, 20–100% |
| Voltage regulation | Off, standard or sensitive |
| Display brightness, scrolling and sleep | For example, to dim the display at night |
| Bank 1–4 switches | **Disabled by default** |
| Power cycle bank 1–4 buttons | **Disabled by default.** Turns a bank off, then on again |
| Power cycle time | **Disabled by default.** How long those buttons keep a bank off, from 5 seconds to 1 hour. Starts at 10 seconds |

Readings refresh every 30 seconds, and settings about once a minute. If the UPS leaves
out a single reading, that entity shows "unknown". If the UPS can't be reached at all,
every entity becomes unavailable until it answers again.

> [!WARNING]
> The bank switches and power cycle buttons cut power at once, without shutting
> anything down first. Check what is plugged into a bank before you enable its
> controls.

## Install

**With HACS:** open HACS, choose **Custom repositories** from the menu, add
`https://github.com/jdgiddings1-dev/ha-panamax-mb1500` as an **Integration**, then
download it and restart Home Assistant.

**By hand:** copy `custom_components/panamax_mb1500` into the `custom_components`
folder of your Home Assistant configuration, then restart.

## Set up

1. Find the card's IP address on the UPS display, under **Setup > System Info**.
   Reserve that address in your router so it doesn't change.
2. In Home Assistant, go to **Settings > Devices & services > Add integration** and
   choose **Panamax MB1500**.
3. Enter the address. Leave the port at 23 unless you changed it on the card.

If the address changes later, choose **Reconfigure** on the integration.

## Remove

1. Go to **Settings > Devices & services > Panamax MB1500**, open the menu next to the
   entry, and choose **Delete**.
2. If you installed it with HACS, remove it there too. If you copied it by hand, delete
   the `custom_components/panamax_mb1500` folder.
3. Restart Home Assistant.

Removing it changes nothing on the UPS. Outlet banks and the buzzer stay the way you
last set them.

## Good to know

- **The card's telnet port has no password.** Anyone who can reach it can switch the
  outlets, so keep it off guest networks and never expose it to the internet.
- **Banks 3 and 4 can turn off early in an outage.** Each has its own battery cutoff
  that you can change here or in the UPS menu. At 100%, a bank may turn off as soon as
  the UPS switches to battery. Put equipment that must stay up on bank 1 or 2.
- **You can't raise a cutoff above the present battery level.** The UPS could turn the
  bank off right away, so the integration refuses.
- **Settings changed on the UPS itself** show up within about a minute.

## What has been tested

Tested on one MB1500 (UPS firmware AO13A5, card firmware V1.3.059.026): setup, all
readings, changing the display settings, and the buzzer command (sent without changing
the setting).

Tested only against a simulated UPS, following the published protocol: switching and
power cycling banks, changing the battery cutoffs and voltage regulation, and what
happens in a real outage. Reports from real units are welcome.

## Problems

Turn on debug logging on the integration's page, reproduce the problem, and attach
the log to an issue. It shows every message sent to and received from the UPS.

## Development

```
pip install -r requirements_test.txt
pytest
```

The tests use a simulated UPS, so no hardware is needed. The protocol is described in
the [MB1500 manual](https://s3.niceforyou.support/products/MB1500/pdf_MB1500_manual.pdf),
pages 8–11.

## License

MIT. This project is not affiliated with or endorsed by Panamax, Furman or Nice.
