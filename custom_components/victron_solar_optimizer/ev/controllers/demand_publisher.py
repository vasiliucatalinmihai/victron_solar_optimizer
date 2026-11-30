"""Publishes EvDemand on the bus every tick (heartbeat) and after any change."""

from __future__ import annotations

from datetime import datetime

from ...shared.bus.message_bus import MessageBus
from ...shared.contracts.battery_request import BatteryRequest
from ...shared.contracts.ev_demand import EvDemand
from ..domain.models.charge_decision import ChargeDecision
from ..domain.models.charge_mode import ChargeMode
from ..domain.models.decision_kind import DecisionKind
from ..domain.models.ev_controls import EvControls
from ..domain.models.ev_snapshot import EvSnapshot
from ..domain.models.trip_plan import TripPlan
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from ..services.ev_settings import EvSettings


class DemandPublisher:
    """Publishes EvDemand on the bus (every 30 s tick doubles as the heartbeat; early ticks after
    control, charger or car changes publish immediately).

    - ``battery_request``: PROTECT while grid-charging (decision GRID) and mode != now_battery
      (X1, YAML want_grid_hold); USE when charging > 300 W in now_battery or off (X3); else NONE.
    - ``wants_solar`` (X2): connected, mode auto / solar_only and soc_est < effective target
      (100 % in an active trip: B2 fix on the EV side). Unknown SoC counts as 0 (YAML).
    - ``energy_needed_kwh = max(target - soc, 0) * capacity / 100``; ``max_power_w = max_amps * V * phases``.
    - ``charge_start`` / ``deadline``: the trip plan while a trip is active, else the last-resort
      grid plan of an active schedule.
    """

    def __init__(self, bus: MessageBus, settings: EvSettings, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._bus = bus
        self._s = settings
        self._t = tuning
        self.last: EvDemand | None = None

    def build(self, now: datetime, snap: EvSnapshot, controls: EvControls, decision: ChargeDecision,
              soc_est: float | None, trip: TripPlan | None, energy_today_kwh: float,
              reason: str = "tick") -> EvDemand:
        mode = controls.mode
        charging = snap.charging(self._t.charging_power_w)
        target = controls.effective_target(now, self._t.trip_target_soc)
        soc = soc_est if soc_est is not None else 0.0
        if decision.kind is DecisionKind.GRID and mode is not ChargeMode.NOW_BATTERY:
            request = BatteryRequest.PROTECT
        elif charging and mode in (ChargeMode.NOW_BATTERY, ChargeMode.OFF):
            request = BatteryRequest.USE
        else:
            request = BatteryRequest.NONE
        connected = snap.connected
        return EvDemand(
            published_at=now,
            dry_run=controls.dry_run,
            connected=connected,
            charging=charging,
            power_w=snap.power_w,
            included_in_house_load=self._s.on_ac_out,
            energy_today_kwh=round(energy_today_kwh, 4),
            battery_request=request,
            wants_solar=connected and mode.is_solar_mode and soc < target,
            soc_pct=soc_est,
            effective_target_soc_pct=target,
            energy_needed_kwh=max(target - soc, 0.0) * self._s.kwh_per_pct,
            max_power_w=float(controls.max_amps) * snap.volts * snap.phases,
            charge_start=trip.start_at if trip is not None else None,
            deadline=trip.departure if trip is not None else None,
            reason=reason,
        )

    def publish(self, demand: EvDemand) -> EvDemand:
        self.last = demand
        self._bus.publish(demand)
        return demand
