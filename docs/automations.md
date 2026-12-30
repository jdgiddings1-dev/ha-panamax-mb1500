# Automation examples

These use the entity IDs you get by default. If you renamed yours, change them to
match. To use one, go to **Settings > Automations & scenes**, create an automation,
choose **Edit in YAML** from the menu, and paste it in.

## Tell me when the power goes out

- **Triggers:** *On battery* turns on, or turns off again
- **Action:** send a notification to your phone

<details>
<summary>YAML</summary>

Replace `notify.mobile_app_your_phone` with the action for your phone.

```yaml
alias: Tell me when the power goes out
triggers:
  - trigger: state
    entity_id: binary_sensor.panamax_mb1500_on_battery
    from: "off"
    to: "on"
    id: power_out
  - trigger: state
    entity_id: binary_sensor.panamax_mb1500_on_battery
    from: "on"
    to: "off"
    id: power_back
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: >-
        {{ 'Power is out' if trigger.id == 'power_out' else 'Power is back' }}
      message: >-
        The UPS battery is at {{ states('sensor.panamax_mb1500_battery') }}%.
```

</details>

## Warn me while there is still time to shut things down

- **Trigger:** *Battery* drops below 50%
- **Condition:** *On battery* is on
- **Action:** send a notification, or shut down your equipment

<details>
<summary>YAML</summary>

```yaml
alias: Warn me when the UPS battery is half empty
triggers:
  - trigger: numeric_state
    entity_id: sensor.panamax_mb1500_battery
    below: 50
conditions:
  - condition: state
    entity_id: binary_sensor.panamax_mb1500_on_battery
    state: "on"
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: UPS battery below 50%
      message: Shut down anything that shouldn't lose power suddenly.
```

</details>

## Dim the display at night

- **Triggers:** 10 PM and 7 AM
- **Action:** set *Display brightness* to 25% or 100%

<details>
<summary>YAML</summary>

```yaml
alias: Dim the UPS display at night
triggers:
  - trigger: time
    at: "22:00:00"
    id: night
  - trigger: time
    at: "07:00:00"
    id: morning
actions:
  - action: number.set_value
    target:
      entity_id: number.panamax_mb1500_display_brightness
    data:
      value: "{{ 25 if trigger.id == 'night' else 100 }}"
```

</details>
