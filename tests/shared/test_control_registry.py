"""ControlRegistry: defaults, restore tracking, wait, listeners, seeding."""

from __future__ import annotations

import asyncio

import pytest

from custom_components.victron_solar_optimizer.shared.services.control_registry import ControlRegistry


def make() -> ControlRegistry:
    r = ControlRegistry()
    r.register("dry_run", True)
    r.register("target_soc", 80)
    return r


class TestControlRegistry:
    def test_defaults_until_restored(self) -> None:
        r = make()
        assert r.get("dry_run") is True and not r.all_restored

    def test_register_is_idempotent(self) -> None:
        r = make()
        r.set("target_soc", 90)
        r.register("target_soc", 10)
        assert r.get("target_soc") == 90

    def test_restore_completes(self) -> None:
        r = make()
        r.set("dry_run", False, restored=True)
        assert not r.all_restored and r.is_restored("dry_run")
        r.mark_restored("target_soc")
        assert r.all_restored and r.get("target_soc") == 80

    def test_listener_fires_on_change_only(self) -> None:
        r = make()
        seen: list[tuple[str, object]] = []
        unsub = r.listen(lambda k, v: seen.append((k, v)))
        r.set("target_soc", 80)
        r.set("target_soc", 85)
        unsub()
        unsub()
        r.set("target_soc", 90)
        assert seen == [("target_soc", 85)]

    def test_set_unknown_key_raises(self) -> None:
        with pytest.raises(KeyError):
            make().set("nope", 1)

    def test_seed_only_when_unrestored(self) -> None:
        r = make()
        r.set("dry_run", False, restored=True)
        r.mark_restored("target_soc")
        assert not r.seed_if_unrestored("dry_run", True)
        assert r.seed_if_unrestored("target_soc", 70)
        assert not r.seed_if_unrestored("target_soc", 60)
        assert r.get("dry_run") is False and r.get("target_soc") == 70

    def test_wait_restored(self) -> None:
        async def scenario() -> tuple[bool, bool]:
            r = make()
            loop = asyncio.get_running_loop()
            loop.call_soon(r.mark_restored, "dry_run")
            loop.call_soon(r.mark_restored, "target_soc")
            ok = await r.async_wait_restored(timeout=1)
            return ok, await r.async_wait_restored(timeout=0.01)

        assert asyncio.run(scenario()) == (True, True)

    def test_wait_restored_times_out_with_defaults(self) -> None:
        async def scenario() -> bool:
            return await make().async_wait_restored(timeout=0.01)

        assert asyncio.run(scenario()) is False

    def test_empty_registry_is_restored(self) -> None:
        assert ControlRegistry().all_restored
