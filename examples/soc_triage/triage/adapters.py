from dataclasses import dataclass


@dataclass
class LocalInventory:
    records: dict[tuple[str, str], bool]

    def critical(self, tenant: str, asset: str) -> bool | None:
        return self.records.get((tenant, asset))
