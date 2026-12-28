"""Follow product dependencies without mistaking a partial scan for clearance."""
from collections import deque


def review(start, inspect, budget=5):
    ready = deque([start])
    discovered = {start}
    affected, missing = [], []
    attempts = 0
    while ready and attempts < budget:
        item = ready.popleft()
        attempts += 1
        try:
            flagged, related = inspect(item)
        except (KeyError, TimeoutError):
            missing.append(item)
            continue
        if flagged:
            affected.append(item)
        for child in related:
            if child not in discovered:
                discovered.add(child)
                ready.append(child)
    return affected, missing + list(ready)


if __name__ == '__main__':
    catalog = {
        'kit': (False, ['sensor', 'spare']),
        'sensor': (True, ['kit', 'seal']),
        'spare': (False, ['seal']),
        'seal': (False, []),
    }
    for limit in (3, 4):
        hits, unknown = review('kit', catalog.__getitem__, limit)
        print(f'{limit} checks: affected={hits}, unresolved={unknown}')
