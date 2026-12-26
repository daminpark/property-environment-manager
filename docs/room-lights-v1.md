# Room Lights V1

House-side package for the IKEA bulbs: `home_assistant/room_lights_package_v1.yaml.tmpl`.

## Why

A bulb's Zigbee group membership lives in the bulb. A guest who flicks a wall
switch about six times factory-resets the bulb; Device Health Events V1 gets it
back on the network, but it comes back outside its room group. Anything sent to
the group then skips it, silently. By December 2026 about fourteen bulbs were in
that state, and the old checkout reset (one command to the group at 11:00) also
missed every bulb that was switched off at the wall at that moment.

## What it does

- **Group keeper.** Every time a bulb named `<house>.<area>.light.<n>` or
  `.lamp.<n>` powers on or finishes pairing, it is added to
  `<house>.<area>.lights` / `.lamps` again. Adding a member that is already
  there does nothing, so this is safe to repeat.
- **Checkout reset, per bulb.** At 11:00 on checkout day the room's bulbs go on
  a list (`sensor.<house>_room_light_reset_pending_v1`, attribute `bulbs`).
  Each bulb is set to full brightness and 2500 K the first time it has power,
  now or days later, and leaves the list only once it reports full brightness.
  Bulbs that were off but powered are switched back off.
- **Stair recovery.** Stair bulbs sit on a relay that is always on, so a hung
  bulb never gets a power cycle. The script cuts the relay for five seconds,
  switches it back on (retrying, because the switch reaches the hub through
  those same bulbs) and puts the stairs back at their level. Pairing opens for
  two minutes only if a stair bulb is still missing forty seconds later (it
  was reset, not hung), so most runs never open the network. It
  runs by itself when a stair bulb has not answered for half an hour (checked
  hourly), at most once in twenty hours and only between 09:00 and 21:00.
- **Manual jobs.** A local-only webhook (`vbr_room_lights_webhook_id` in the
  box's `secrets.yaml`) takes `{"do": "stairs"}` (add `"pairing": true` to open pairing anyway) or
  `{"do": "reset", "groups": ["light.<house>_<area>_lights"]}`.

The Guest App does not rely on the groups: it sends each change to the room's
bulbs by name and reads them back (vbr-platform, `manual/api/ha-proxy.js`).

## Install

Render with the house number in place of `__HOUSE__`, copy to the box's
`packages/room_lights_v1.yaml`, add a random `vbr_room_lights_webhook_id` to
`secrets.yaml`, run the config check, restart Core. Installed on both houses on
26 December 2026; it replaced the "Reset Lights on Checkout" automation.

## Tests

`python -m pytest tests/test_room_lights_package.py`
