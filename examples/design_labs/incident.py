"""Read-only incident triage. Swap choose() for a model adapter to experiment."""


def choose(seen):
    if 'traffic' not in seen:
        return 'traffic'
    return 'rollout' if seen['traffic'] == 'one region' else 'upstream'


def investigate(tools, policy=choose, budget=2):
    seen = {}
    for _ in range(budget):
        action = policy(seen.copy())
        if not isinstance(action, str) or action not in tools or action in seen:
            return 'escalate', seen
        try:
            seen[action] = tools[action]()
        except TimeoutError:
            return 'escalate', seen
        # Only the host can decide the evidence is sufficient.
        if seen.get('traffic') == 'one region' and seen.get('rollout') == 'recent':
            return 'page release owner', seen
        if seen.get('traffic') == 'global' and seen.get('upstream') == 'down':
            return 'page provider liaison', seen
    return 'escalate', seen


if __name__ == '__main__':
    probes = {
        'traffic': lambda: 'one region',
        'rollout': lambda: 'recent',
        'upstream': lambda: 'down',
    }
    decision, trace = investigate(probes)
    print(' -> '.join(trace), '->', decision)
