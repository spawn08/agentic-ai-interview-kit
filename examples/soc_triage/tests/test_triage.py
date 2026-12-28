from unittest import TestCase
from unittest.mock import Mock

from triage.adapters import LocalInventory
from triage.application import Inventory, triage
from triage.domain import Alert, Queue, route


class TriageTests(TestCase):
    def test_only_explicit_low_and_noncritical_use_standard_queue(self):
        self.assertIs(route('low', False), Queue.STANDARD)
        self.assertIs(route('unknown', False), Queue.REVIEW)
        self.assertIs(route('low', None), Queue.REVIEW)
        self.assertIs(route('low', True), Queue.URGENT)

    def test_out_of_scope_denied_before_lookup(self):
        inventory = Mock(spec=Inventory)
        for scope in ('south', ''):
            with self.assertRaises(PermissionError):
                triage(scope, Alert('north', 'A17', 'low', 'billing'), inventory)
        inventory.critical.assert_not_called()

    def test_high_does_not_wait_for_inventory(self):
        inventory = Mock(spec=Inventory)
        alert = Alert('north', 'A20', 'high', 'demo')
        self.assertIs(triage('north', alert, inventory), Queue.URGENT)
        inventory.critical.assert_not_called()

    def test_timeout_never_downgrades_to_standard(self):
        inventory = Mock(spec=Inventory)
        inventory.critical.side_effect = TimeoutError
        alert = Alert('north', 'A17', 'low', 'billing')
        self.assertIs(triage('north', alert, inventory), Queue.REVIEW)
        inventory.critical.assert_called_once_with('north', 'billing')

    def test_other_tenants_record_is_not_evidence(self):
        inventory = LocalInventory({('south', 'demo'): False})
        alert = Alert('north', 'A19', 'low', 'demo')
        self.assertIs(triage('north', alert, inventory), Queue.REVIEW)
