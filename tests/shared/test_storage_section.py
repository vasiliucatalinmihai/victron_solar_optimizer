"""StorageSection: load once, delayed save, flush when dirty, remove."""

from __future__ import annotations

import asyncio

from custom_components.victron_solar_optimizer.shared.services.storage_section import StorageSection
from tests.fakes.fake_store import FakeStore


class TestStorageSection:
    def test_load_and_set_schedules_delayed_save(self) -> None:
        async def scenario() -> None:
            store = FakeStore({"a": 1})
            s = StorageSection(store, "x")
            assert await s.async_load() == {"a": 1}
            s.set("b", 2)
            assert store.pending is not None and store.save_count == 0
            store.fire_delayed()
            assert store.saved == {"a": 1, "b": 2}
            await s.async_flush()  # not dirty any more
            assert store.save_count == 1

        asyncio.run(scenario())

    def test_flush_writes_when_dirty(self) -> None:
        async def scenario() -> None:
            store = FakeStore()
            s = StorageSection(store, "x")
            assert await s.async_load() == {}
            s.replace({"k": [1, 2]})
            await s.async_flush()
            assert store.saved == {"k": [1, 2]} and store.save_count == 1
            data = s.data
            data["k"] = "mutated"
            assert s.get("k") == [1, 2]

        asyncio.run(scenario())

    def test_non_dict_on_disk_is_empty_and_remove(self) -> None:
        async def scenario() -> None:
            store = FakeStore(["junk"])
            s = StorageSection(store, "x")
            assert await s.async_load() == {}
            await s.async_remove()
            assert store.removed and s.data == {}

        asyncio.run(scenario())
