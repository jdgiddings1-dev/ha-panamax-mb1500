# Known limitations

- **Very short outages can be missed.** Readings refresh every 30 seconds, and settings
  changed on the UPS itself show up within about a minute.
- **There is no estimate of the time left on battery.** The UPS only mentions it during
  an outage, and the integration doesn't show it.
- **A self-test can't be started from Home Assistant.** Use **UPS Test** in the UPS
  menu.
- **Some settings are only in the UPS menu:** the external battery and everything about
  infrared.
- **There is no energy (kWh) sensor.** You can make one from *Power* with Home
  Assistant's Integral helper.
- **You can't raise a battery cutoff above the present battery level.** The UPS turns
  a bank off when the battery is below its cutoff, so it could lose power at once.
- **The card's telnet port has no password.** Anyone who can reach it can switch the
  outlets. The safest setup is a firewall rule that lets only Home Assistant reach the
  card.
- **The card's web page and FTP server are open too.** On the card this was tested with,
  neither asked for a login. You can turn FTP off on the card's administration page, and
  the integration doesn't use it. Leave the web page's login off: setup and
  **Reconfigure** read the serial number there and can't log in.
