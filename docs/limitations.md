# Known limitations

What this integration can't do, or can't do well:

- **It can miss very short outages.** It reads the UPS every 30 seconds. Settings
  changed on the UPS itself show up within about a minute.
- **It doesn't show the time left on battery.** The UPS only mentions that during an
  outage.
- **It has no energy (kWh) sensor.** You can make one from *Power* with Home
  Assistant's Integral helper.
- **It can't start a self-test, or change the external battery and infrared settings.**
  Use the UPS menu for those.
- **It won't raise a battery cutoff above the present battery level.** This is on
  purpose: the UPS turns a bank off when the battery is below its cutoff, so the bank
  could lose power at once.
- **It can't log in to the card's web page.** Setup and **Reconfigure** read the serial
  number there, so leave the page's login off.

For what to know about the card itself, see
[Security](https://github.com/jdgiddings1-dev/ha-panamax-mb1500#security).
