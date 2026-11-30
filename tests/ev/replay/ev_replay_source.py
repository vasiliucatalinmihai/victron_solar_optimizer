"""ReplaySource that parses only the entities the EV replay needs (keeps the replay fast)."""

from __future__ import annotations

import gzip
import json
from datetime import datetime
from pathlib import Path

from tests.fakes.fake_state import FakeState
from tests.replay.replay_source import ReplaySource

EV_ENTITIES = frozenset({
    "sensor.yard_duosida_mode3_32a_power", "sensor.yard_duosida_mode3_32a_current",
    "sensor.yard_duosida_mode3_32a_voltage", "sensor.yard_duosida_mode3_32a_status",
    "switch.yard_duosida_mode3_32a_charging", "switch.yard_duosida_mode3_32a_plug_and_charge",
    "number.yard_duosida_mode3_32a_max_current", "sensor.yard_2019_mx_30_charge_level",
    "binary_sensor.yard_2019_mx_30_plugged_in", "device_tracker.yard_2019_mx_30_device_tracker",
    "button.yard_2019_mx_30_refresh_status",
    "sensor.ev_solar_headroom", "sensor.ev_solar_headroom_5_min_mean", "sensor.ev_car_soc_estimate",
    "sensor.house_power_without_ev", "input_number.victron_solar_battery_share",
    "sensor.gx_device_consumption_power_l1_2", "sensor.gx_device_grid_power_l1_2",
    "sensor.gx_device_pv_power_2", "sensor.gx_device_dc_battery_power_2",
    "sensor.gx_device_dc_battery_charge_2", "sun.sun",
    "input_select.ev_charge_mode", "input_number.ev_target_soc", "input_number.ev_min_soc",
    "input_number.ev_max_amps", "input_number.ev_grid_target_soc",
    "input_number.ev_current_change_interval", "input_boolean.ev_trip_mode",
    "input_datetime.ev_trip_departure", "input_boolean.ev_grid_charge_tonight",
    "input_boolean.ev_dry_run", "input_number.ev_car_max_amps_low", "input_number.ev_car_max_amps_high",
    "input_text.ev_controller_status",
})


_KEY = '"entity_id": "'


class EvReplaySource(ReplaySource):
    """ReplaySource limited to ``EV_ENTITIES``: lines of other entities are skipped before parsing."""

    def __init__(self, path: Path | str, entity_ids: frozenset[str] = EV_ENTITIES) -> None:
        self._wanted = entity_ids
        super().__init__(path)

    def _load(self) -> None:
        rows: list[FakeState] = []
        opener = gzip.open if self._path.suffix == ".gz" else open
        with opener(self._path, "rt", encoding="utf-8") as fh:
            for line in fh:
                i = line.find(_KEY)
                if i < 0:
                    continue
                start = i + len(_KEY)
                if line[start:line.find('"', start)] not in self._wanted:
                    continue
                raw = json.loads(line)
                if raw["entity_id"] not in self._wanted:
                    continue
                t = datetime.fromisoformat(raw["t"])
                changed = raw.get("last_changed")
                rows.append(FakeState(raw["entity_id"], str(raw["state"]), dict(raw.get("attributes") or {}),
                                      last_changed=datetime.fromisoformat(changed) if changed else t,
                                      last_updated=t, last_reported=t))
        rows.sort(key=lambda s: (s.entity_id, s.last_updated))
        for st in rows:
            self._times.setdefault(st.entity_id, []).append(st.last_updated)  # type: ignore[arg-type]
            self._states.setdefault(st.entity_id, []).append(st)
