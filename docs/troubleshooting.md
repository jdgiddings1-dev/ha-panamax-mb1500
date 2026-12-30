# Troubleshooting

<details>
<summary>Setup says "Could not connect to the network card"</summary>

Home Assistant can't reach the address you entered on port 23 or port 80.

1. Compare the address with the one on the UPS display, under **Setup > System Info**.
2. Open `http://` followed by that address in a browser. You should see a page titled
   **BlueBOLT-CV1**.
3. If your devices are on separate networks, let Home Assistant reach the card on both
   ports.

</details>

<details>
<summary>The UPS isn't discovered</summary>

Home Assistant finds the card by its MAC address, which starts with `10:65:A3`. It looks
when it starts, about once an hour, and when the card asks the router for an address, but
only on its own network. If the UPS is on another network, Home Assistant only sees it
when a router integration tracks the card.

You can always add the UPS by hand with its address. Do that too if you changed the
card's telnet port, because a discovered UPS is set up on port 23.

</details>

<details>
<summary>Setup says "Connected, but the UPS did not answer"</summary>

The card works, but the UPS is not responding through it. It can be busy with something
else that talks to it.

1. Close other telnet connections to the card.
2. Wait a minute and try again.

</details>

<details>
<summary>Setup says that the web page shows no BlueBOLT serial number</summary>

The address belongs to another device, or to a card with a different web page, such as
the BlueBOLT-CV2. If it is a BlueBOLT card, please open an issue.

</details>

<details>
<summary>All entities are unavailable</summary>

The UPS can't be reached. The integration keeps trying, and recovers by itself once the
UPS answers.

1. Check that the card's network cable is connected and its lights are on.
2. Check whether its address changed. Home Assistant only notices that by itself when it
   can discover the UPS. If it doesn't, choose **Reconfigure** on the integration and
   enter the new address. Your entities and their history are kept.

</details>

<details>
<summary>One entity is unknown</summary>

The UPS left out that value for a few minutes, which can happen when it is busy. It
normally returns with one of the next updates. If it stays unknown, please open an issue
and attach the diagnostics.

</details>

<details>
<summary>A change fails with "the UPS did not confirm it"</summary>

The command was sent, but the answer got lost. **Check the entity, or the UPS itself,
before you try again.** This matters most for a power cycle: a second one would cut the
power twice.

</details>

<details>
<summary>Bank 3 or 4 turned off, or doesn't turn on, while the others work</summary>

Banks 3 and 4 turn off when the battery drops below their cutoff. At 100%, that can be as
soon as the UPS switches to battery. Lower **Bank 3 battery cutoff** or **Bank 4 battery
cutoff**, or move the equipment to bank 1 or 2, which have no cutoff.

Raising a cutoff above the present battery level can turn the bank off right away. The
manual also says that the UPS only switches banks 3 and 4 while the battery is above their
cutoff, so with a high cutoff they may not turn on again after a power cycle.

</details>

**Still stuck?** Right after the problem happens, open the menu on the integration's page,
choose **Download diagnostics**, and attach the file to an issue. It holds the latest
messages to and from the UPS. The card's address, MAC address and serial number are left
out.
