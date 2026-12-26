from __future__ import annotations

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / "home_assistant" / "room_lights_package_v1.yaml.tmpl").read_text(
    encoding="utf-8"
)


def render(house: str) -> str:
    return TEMPLATE.replace("__HOUSE__", house)


def block(rendered: str, key: str) -> str:
    """One automation (by id) or script (by key), up to the next one."""
    for marker, following in ((f'  - id: "{key}"', '\n  - id: "'), (f"  {key}:", "\n  room_lights_v1_")):
        if marker in rendered:
            start = rendered.index(marker)
            end = rendered.find(following, start + len(marker))
            section_end = rendered.find("\nautomation:", start)
            ends = [e for e in (end, section_end) if e != -1]
            return rendered[start : min(ends)] if ends else rendered[start:]
    raise AssertionError(key)


@pytest.mark.parametrize("house", ["193", "195"])
def test_every_bulb_is_put_back_in_its_room_group_when_it_powers_on_or_re_pairs(house: str) -> None:
    # 26 Dec 2026: bulbs that reset and rejoined were outside their room group
    # for months, so anything sent to the group skipped them.
    rendered = render(house)
    keeper = block(rendered, f"room_lights_v1_{house}_group_keeper")

    assert "__HOUSE__" not in rendered
    assert "topic: zigbee2mqtt/bridge/event" in keeper
    assert "kind == 'device_announce'" in keeper
    assert "kind == 'device_interview' and interview_status == 'successful'" in keeper
    assert f"parts[0] == '{house}'" in keeper
    assert "parts[2] in ['light', 'lamp']" in keeper
    assert "topic: zigbee2mqtt/bridge/request/group/members/add" in keeper
    assert "mode: parallel" in keeper


@pytest.mark.parametrize("house", ["193", "195"])
def test_a_checkout_queues_the_rooms_bulbs_and_each_is_reset_once_it_has_power(house: str) -> None:
    rendered = render(house)
    checkout = block(rendered, f"room_lights_v1_{house}_checkout_reset")
    deliver = block(rendered, f"room_lights_v1_{house}_reset_deliver")

    assert checkout.count("trigger: calendar") == 10
    assert checkout.count('offset: "11:00:00"') == 10
    assert "calendar.193195vbr_calendar" in checkout
    assert f"input_boolean.renovation_mode_{house}" in checkout
    assert "'blocked' not in s and 'shut down' not in s" in checkout
    assert f"script.room_lights_v1_{house}_queue_reset" in checkout
    # The old one-shot command is gone: nothing here talks to a light directly.
    assert "light.turn_on" not in checkout

    # Delivered at once when queued, or when the bulb next announces itself.
    assert "event_type: vbr_room_light_reset" in deliver
    assert "payload.get('type', '') == 'device_announce' and entity in pending" in deliver
    assert "brightness_pct: 100" in deliver
    assert "color_temp_kelvin: 2500" in deliver
    # A bulb leaves the queue only after it reports full brightness.
    assert "(state_attr(bulb, 'brightness') | int(0)) >= 250" in deliver
    assert 'remove: "{{ confirmed }}"' in deliver
    assert f"sensor.{house}_room_light_reset_pending_v1" in deliver


@pytest.mark.parametrize("house", ["193", "195"])
def test_stair_recovery_power_cycles_the_relay_once_and_always_switches_it_back_on(house: str) -> None:
    rendered = render(house)
    recover = block(rendered, f"room_lights_v1_{house}_stair_recover")
    schedule = block(rendered, f"room_lights_v1_{house}_maintenance")

    relay = f"switch.{house}_stairway_lightswitch_relay"
    assert relay in recover
    # Only from a relay that is on, and the switch-on is retried: on 193 the
    # first attempt failed because the switch reaches the hub through the very
    # bulbs it had just cut.
    assert "{{ is_state(relay, 'on') }}" in recover
    assert recover.index("switch.turn_off") < recover.index("switch.turn_on") < recover.index("permit_join")
    # The network is opened only for a bulb that the power cycle did not bring
    # back (or on request), and for two minutes, not for every run.
    assert "repeat.index == 2 and (pairing | default(false) | bool or ns.missing > 0)" in recover
    assert '"time": 120' in recover
    assert recover.count("permit_join") == 1
    assert recover.count("switch.turn_off") == 1
    assert "is_state(relay, 'on') or repeat.index >= 20" in recover
    assert "mode: single" in recover

    # Hourly check: a bulb silent for half an hour, at most one try in twenty
    # hours, daytime only (bulbs come back at full brightness for a moment).
    assert "trigger: time_pattern" in schedule and "minutes: 30" in schedule
    assert "light.state == 'unavailable'" in schedule
    assert "(now() - light.last_changed).total_seconds() >= 1800" in schedule
    assert "(now() - last).total_seconds() >= 72000" in schedule
    assert "ns.missing > 0 and rested and 9 <= now().hour < 21" in schedule
    assert "webhook_id: !secret vbr_room_lights_webhook_id" in schedule
    assert "local_only: true" in schedule
