# Panamax MB1500 for Home Assistant

The Panamax MB1500 is a 1500 VA rack-mount [battery backup](https://panamax.com/battery-backups)
for home theater and network equipment, with four outlet banks that can be switched
separately. This custom integration lets Home Assistant monitor and control it over
your local network, through the BlueBOLT-CV1 card. It doesn't use the BlueBOLT cloud,
and it leaves the USB port free for a NAS or computer.

## Use cases

With the UPS in Home Assistant, you can:

- Get a message on your phone when the power goes out, and when it comes back.
- Shut down computers or a NAS in time, based on the battery level.
- See how much power your rack or home theater uses, and how loaded the UPS is.
- Decide which equipment stays on longest in an outage, by setting the battery cutoffs.
- Restart a modem or router that hangs, without walking over to it.
- Dim the display at night, or keep the outage alarm quiet while you sleep.

## Supported devices

| Device | Status |
|---|---|
| Panamax MB1500 with a BlueBOLT-CV1 card | **Works** |
| Panamax MB1500 with a BlueBOLT-CV2 card | Not tried. Its manual says it takes the same telnet commands, but setup reads the serial number from the CV1's web page and may stop there. |
| Furman F1500-UPS | Not tried. It uses the same commands. |
| Any of these with the RS-232 card that came with it | Doesn't work. The integration needs a network card. |

If you try one of the others, please open an issue and say how it went.

You also need Home Assistant 2026.12 or newer, able to reach the card on ports 23
(telnet) and 80 (web).

## What you get

| Entity | Notes |
|---|---|
| Power, load, battery | Watts, % of capacity, % charged |
| Input voltage, output voltage, output current | |
| Power status | Normal, power lost, undervoltage, overvoltage, recovering or self-test |
| On battery, low battery | For [outage automations](https://github.com/jdgiddings1-dev/ha-panamax-mb1500/blob/main/docs/automations.md) |
| Bank 1–4 | Whether each outlet bank is on |
| Buzzer | Turns the outage alarm on or off |
| Bank 3–4 battery cutoff | The bank turns off in an outage when the battery drops below this, 20–100%. Above the present battery level, it can turn off right away |
| Voltage regulation | Off, standard or sensitive |
| Display brightness, scrolling and sleep | For example, to dim the display at night |
| Bank 1–4 switches | **Disabled by default** |
| Power cycle bank 1–4 buttons | **Disabled by default.** Turns a bank off, then on again |
| Power cycle time | **Disabled by default.** How long those buttons keep a bank off, from 5 to 65,536 seconds (about 18 hours). Starts at 10 seconds |

Readings refresh every 30 seconds, and settings about once a minute. If the UPS leaves
out a single reading, that entity shows "unknown". If the UPS can't be reached at all,
every entity becomes unavailable until it answers again.

> [!WARNING]
> The bank switches and power cycle buttons cut power at once, without shutting
> anything down first. Check what is plugged into a bank before you enable its
> controls.

## Security

The BlueBOLT-CV1 card has little protection of its own, with or without this
integration:

- **Telnet has no password.** Anyone who can reach port 23 can switch the outlets.
- **The web page and FTP server can be open too.** On the card this was tested with,
  neither asked for a login. You can turn FTP off on the card's administration page. The
  integration doesn't use it.

> [!IMPORTANT]
> Keep the card off guest networks and never expose it to the internet. The safest setup
> is a firewall rule that lets only Home Assistant reach it, on ports 23 and 80.

## Install

**With HACS:** open HACS, choose **Custom repositories** from the menu, add
`https://github.com/jdgiddings1-dev/ha-panamax-mb1500` as an **Integration**, then
download it and restart Home Assistant.

**By hand:** copy `custom_components/panamax_mb1500` into the `custom_components`
folder of your Home Assistant configuration, then restart.

## Set up

Home Assistant often finds the UPS by itself. If it's shown as discovered under
**Settings > Devices & services**, choose **Add** there and confirm.

Otherwise, add it by hand:

1. Find the card's IP address on the UPS display, under **Setup > System Info**.
   Reserve that address in your router so it doesn't change.
2. In Home Assistant, go to **Settings > Devices & services > Add integration** and
   choose **Panamax MB1500**.
3. Enter the address. Leave the port at 23 unless you changed it on the card.

If the address changes later and Home Assistant can see that, it follows the UPS by
itself. If not, choose **Reconfigure** on the integration.

## More help

- [Automation examples](https://github.com/jdgiddings1-dev/ha-panamax-mb1500/blob/main/docs/automations.md): outage alerts, a low battery warning, and
  dimming the display at night
- [Troubleshooting](https://github.com/jdgiddings1-dev/ha-panamax-mb1500/blob/main/docs/troubleshooting.md): setup errors, missing values, and banks that
  turn off early
- [Known limitations](https://github.com/jdgiddings1-dev/ha-panamax-mb1500/blob/main/docs/limitations.md)

## What has been tested

Tested on one MB1500 (UPS firmware AO13A5, card firmware V1.3.059.026): setup, all
readings, changing the display settings, and the buzzer command (sent without changing
the setting).

Tested only against a simulated UPS, following the published protocol: switching and
power cycling banks, changing the battery cutoffs and voltage regulation, and what
happens in a real outage. Reports from real units are welcome.

## Remove

1. Go to **Settings > Devices & services > Panamax MB1500**, open the menu next to the
   entry, and choose **Delete**.
2. If you installed it with HACS, remove it there too. If you copied it by hand, delete
   the `custom_components/panamax_mb1500` folder.
3. Restart Home Assistant.

Removing it changes nothing on the UPS. Outlet banks and the buzzer stay the way you
last set them.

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
