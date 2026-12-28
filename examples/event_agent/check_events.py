"""Simulate a quiet delivery, redelivery and storage outage without a broker."""

import asyncio
import os
from unittest.mock import AsyncMock, Mock

os.environ.update(
    AGENT_MODEL="offline", PRICING_INPUT_PER_MILLION="0", PRICING_OUTPUT_PER_MILLION="0"
)
from incident_agent.events import Event
from incident_agent.intake import EventProcessor


async def check():
    event = Event(
        event_id="one",
        event_type="metric",
        source="api",
        timestamp="2026-01-01T00:00:00Z",
        payload={},
    )

    async def deliveries():
        for offset in range(3):
            yield event, offset

    worker = EventProcessor()
    worker._consumer = Mock(consume=deliveries, commit=AsyncMock())
    worker._dedup = AsyncMock()
    worker._dedup.is_duplicate.side_effect = [False, True, TimeoutError()]
    worker._aggregator = AsyncMock()
    worker._rules = Mock()
    worker._rules.evaluate.return_value = []
    try:
        await worker.run()
    except TimeoutError:
        pass
    else:
        raise AssertionError("storage outage must stop processing")
    worker._aggregator.add_event.assert_awaited_once_with(event)
    worker._dedup.mark_processed.assert_awaited_once_with("one")
    assert [call.args[0] for call in worker._consumer.commit.await_args_list] == [0, 1]
    print("Duplicate skipped; failed offset not committed")


if __name__ == "__main__":
    asyncio.run(check())
