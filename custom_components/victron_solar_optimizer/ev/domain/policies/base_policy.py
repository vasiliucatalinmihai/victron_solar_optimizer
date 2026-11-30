"""Template method for one charge mode: snapshot + budget + controls -> ChargeDecision."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models.charge_action import ChargeAction
from ..models.charge_decision import ChargeDecision
from ..models.charge_mode import ChargeMode
from ..models.decision_kind import DecisionKind
from ..models.policy_input import PolicyInput
from ..rules.current_adjuster import CurrentAdjuster
from ..rules.hysteresis import Hysteresis
from ..tuning import DEFAULT_TUNING, EvTuning
from .status_text import StatusText


class ChargePolicy(ABC):
    """Template method for one charge mode (spec 2.1 "Decision tree", in priority order).

    1. ``_off`` (Off mode only) -> OFF.
    2. not connected -> UNPLUGGED; if the charging switch is still on it is switched off (B12 fix).
    3. soc_est >= effective target (100 % in an active trip) -> FULL (stop if running).
    4. ``_grid_reason`` (mode specific) -> GRID at max amps (start, or adjust if running).
    5. ``_solar_ok`` (mode specific: Auto / Solar only and the sun is up) -> solar branch:
       running: stop if head5 < 1100 W and ran >= 10 min, else adjust (instantaneous headroom);
       not running: start at int(head5 / V) if head5 >= 1600 W and off >= 5 min, else wait (sun).
    6. otherwise WAIT (stop if running).
    ``want_grid_hold`` (X1) is set on GRID unless the mode lets the house battery help.
    """

    mode: ChargeMode
    holds_battery_on_grid: bool = True

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning
        self._hysteresis = Hysteresis(tuning)
        self._adjuster = CurrentAdjuster(tuning)

    # --- template ------------------------------------------------------------------------------
    def decide(self, inp: PolicyInput) -> ChargeDecision:
        off = self._off(inp)
        if off is not None:
            return off
        snap = inp.snapshot
        solar_ok = self._solar_ok(inp)
        if not snap.connected:
            if snap.switch_on:
                return ChargeDecision(DecisionKind.UNPLUGGED, ChargeAction.STOP, None,
                                      StatusText.UNPLUGGED_STOP, solar_window=solar_ok)
            return ChargeDecision(DecisionKind.UNPLUGGED, ChargeAction.NONE, None,
                                  StatusText.UNPLUGGED, solar_window=solar_ok)
        target = inp.controls.effective_target(inp.now, self._t.trip_target_soc)
        if inp.soc >= target:
            if snap.switch_on:
                return ChargeDecision(DecisionKind.FULL, ChargeAction.STOP, None,
                                      StatusText.stop(StatusText.target_reached(target)),
                                      solar_window=solar_ok)
            return ChargeDecision(DecisionKind.FULL, ChargeAction.NONE, None,
                                  StatusText.full(target), solar_window=solar_ok)
        reason = self._grid_reason(inp)
        if reason:
            return self._grid(inp, reason, solar_ok)
        if solar_ok:
            return self._solar(inp)
        if snap.switch_on:
            return ChargeDecision(DecisionKind.WAIT, ChargeAction.STOP, None,
                                  StatusText.stop(StatusText.NO_SUN))
        return ChargeDecision(DecisionKind.WAIT, ChargeAction.NONE, None, StatusText.WAIT)

    # --- hooks ---------------------------------------------------------------------------------
    def _off(self, inp: PolicyInput) -> ChargeDecision | None:
        return None

    @abstractmethod
    def _grid_reason(self, inp: PolicyInput) -> str | None:
        """Why to grid-charge now ('' / None = no reason)."""

    def _solar_ok(self, inp: PolicyInput) -> bool:
        return False

    # --- shared branches -----------------------------------------------------------------------
    def _trip_reason(self, inp: PolicyInput) -> str | None:
        """Active trip whose planned start has come (Auto and Solar only, YAML parity)."""
        trip = inp.trip
        if trip is not None and inp.controls.trip_active(inp.now) and trip.is_due(inp.now):
            return f"trip at {trip.departure.strftime('%H:%M')}"
        return None

    def _grid(self, inp: PolicyInput, reason: str, solar_ok: bool) -> ChargeDecision:
        amps = inp.max_amps
        if inp.snapshot.switch_on:
            return ChargeDecision(DecisionKind.GRID, ChargeAction.ADJUST, amps,
                                  StatusText.grid_adjust(amps, reason),
                                  want_grid_hold=self.holds_battery_on_grid, solar_window=solar_ok)
        return ChargeDecision(DecisionKind.GRID, ChargeAction.START, amps,
                              StatusText.grid_start(amps, reason),
                              want_grid_hold=self.holds_battery_on_grid, solar_window=solar_ok)

    def _solar(self, inp: PolicyInput) -> ChargeDecision:
        snap = inp.snapshot
        in_state = snap.switch_state_for()
        if snap.switch_on:
            if self._hysteresis.should_stop(inp.headroom5_w, in_state):
                return ChargeDecision(DecisionKind.WAIT, ChargeAction.STOP, None,
                                      StatusText.stop(StatusText.NOT_ENOUGH_SUN), solar_window=True)
            amps = self._adjuster.adjust(snap.amps_now, inp.headroom_w, snap.volts, snap.phases,
                                         inp.min_amps, inp.max_amps)
            return ChargeDecision(DecisionKind.SOLAR, ChargeAction.ADJUST, amps,
                                  StatusText.solar_adjust(amps), solar_window=True)
        if self._hysteresis.should_start(inp.headroom5_w, in_state):
            amps = self._adjuster.solar_start(inp.headroom5_w, snap.volts, snap.phases,
                                              inp.min_amps, inp.max_amps)
            return ChargeDecision(DecisionKind.SOLAR, ChargeAction.START, amps,
                                  StatusText.solar_start(amps), solar_window=True)
        return ChargeDecision(DecisionKind.WAIT, ChargeAction.NONE, None, StatusText.WAIT_SUN,
                              solar_window=True)
