"""MessageBus: delivery, latest cache, unsubscribe, re-entrancy queue, handler isolation."""

from __future__ import annotations

from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus


class Ping:
    def __init__(self, n: int) -> None:
        self.n = n


class Pong:
    def __init__(self, n: int) -> None:
        self.n = n


class TestMessageBus:
    def test_delivers_and_caches_latest(self) -> None:
        bus = MessageBus()
        got: list[int] = []
        bus.subscribe(Ping, lambda m: got.append(m.n))
        bus.publish(Ping(1))
        bus.publish(Ping(2))
        assert got == [1, 2]
        latest = bus.latest(Ping)
        assert latest is not None and latest.n == 2
        assert bus.latest(Pong) is None

    def test_unsubscribe_is_idempotent(self) -> None:
        bus = MessageBus()
        got: list[int] = []
        unsub = bus.subscribe(Ping, lambda m: got.append(m.n))
        unsub()
        unsub()
        bus.publish(Ping(1))
        assert got == []

    def test_publish_inside_handler_is_delivered_after_current_dispatch(self) -> None:
        bus = MessageBus()
        order: list[str] = []

        def on_ping_a(m: Ping) -> None:
            order.append(f"a{m.n}")
            if m.n == 1:
                bus.publish(Pong(1))
                bus.publish(Ping(2))
            order.append(f"a{m.n}-end")

        bus.subscribe(Ping, on_ping_a)
        bus.subscribe(Ping, lambda m: order.append(f"b{m.n}"))
        bus.subscribe(Pong, lambda m: order.append(f"pong{m.n}"))
        bus.publish(Ping(1))
        assert order == ["a1", "a1-end", "b1", "pong1", "a2", "a2-end", "b2"]

    def test_latest_updated_at_publish_time_even_when_queued(self) -> None:
        bus = MessageBus()
        seen: list[int | None] = []

        def handler(m: Ping) -> None:
            if m.n == 1:
                bus.publish(Pong(7))
                latest = bus.latest(Pong)
                seen.append(latest.n if latest else None)

        bus.subscribe(Ping, handler)
        bus.publish(Ping(1))
        assert seen == [7]

    def test_failing_handler_does_not_stop_others(self) -> None:
        bus = MessageBus()
        got: list[int] = []

        def boom(_m: Ping) -> None:
            raise RuntimeError("boom")

        bus.subscribe(Ping, boom)
        bus.subscribe(Ping, lambda m: got.append(m.n))
        bus.publish(Ping(1))
        bus.publish(Ping(2))
        assert got == [1, 2]

    def test_ping_pong_loop_does_not_recurse(self) -> None:
        bus = MessageBus()
        depth = {"now": 0, "max": 0}

        def relay(m: object) -> None:
            depth["now"] += 1
            depth["max"] = max(depth["max"], depth["now"])
            n = m.n  # type: ignore[attr-defined]
            if n < 50:
                bus.publish(Pong(n + 1) if isinstance(m, Ping) else Ping(n + 1))
            depth["now"] -= 1

        bus.subscribe(Ping, relay)
        bus.subscribe(Pong, relay)
        bus.publish(Ping(0))
        assert depth["max"] == 1
        latest = bus.latest(Ping)
        assert latest is not None and latest.n == 50

    def test_clear_drops_everything(self) -> None:
        bus = MessageBus()
        got: list[int] = []
        bus.subscribe(Ping, lambda m: got.append(m.n))
        bus.publish(Ping(1))
        bus.clear()
        bus.publish(Ping(2))
        assert got == [1]
        assert bus.latest(Ping) is not None  # re-cached after clear


class TestFakeBusRecorder:
    def test_records_by_type(self) -> None:
        from tests.fakes.fake_bus_recorder import FakeBusRecorder

        bus = MessageBus()
        rec = FakeBusRecorder(bus, Ping, Pong)
        bus.publish(Ping(1))
        bus.publish(Pong(2))
        bus.publish(Ping(3))
        assert [m.n for m in rec.messages(Ping)] == [1, 3]
        last = rec.last(Pong)
        assert last is not None and last.n == 2
        rec.stop()
        bus.publish(Ping(4))
        assert len(rec.messages_seen) == 3
