from .adapters import LocalInventory
from .application import triage
from .domain import Alert


def main():
    # In a service this scope comes from verified identity, not the payload.
    assigned_tenant = 'north'
    inventory = LocalInventory({('north', 'billing'): True, ('north', 'demo'): False})
    alerts = [
        Alert('north', 'A17', 'low', 'billing'),
        Alert('north', 'A18', 'low', 'unlisted'),
        Alert('north', 'A19', 'low', 'demo'),
    ]
    for alert in alerts:
        queue = triage(assigned_tenant, alert, inventory)
        print(f'{alert.event_id}: {queue.value}')


if __name__ == '__main__':
    main()
