from typing import Protocol

from .domain import Alert, Queue, route


class Inventory(Protocol):
    def critical(self, tenant: str, asset: str) -> bool | None: ...


def triage(tenant: str, alert: Alert, inventory: Inventory) -> Queue:
    if not tenant.strip() or tenant != alert.tenant:
        raise PermissionError('Alert outside assigned tenant')
    if alert.severity == 'high':
        return route(alert.severity, None)  # Do not wait for enrichment.
    try:
        critical = inventory.critical(tenant, alert.asset)
    except TimeoutError:
        critical = None
    return route(alert.severity, critical)
