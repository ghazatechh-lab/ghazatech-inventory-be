"""Unit checks for rack transfer balances; tenant integration needs real fixtures."""
from types import SimpleNamespace
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from apps.inventory.rack_transfer import plan_transfer, stock_options, whole_number


class RackTransferBalanceTests(SimpleTestCase):
    def test_partial_transfer_preserves_total(self):
        self.assertEqual(plan_transfer(40, 15, 40, 15, 10, 0, 0), (30, 25))

    def test_full_transfer(self):
        self.assertEqual(plan_transfer(40, 15, 40, 15, 40, 0, 0), (0, 55))

    def test_unallocated_source(self):
        self.assertEqual(plan_transfer(21, 0, 21, 0, 10, 0, 0), (11, 10))

    def test_reject_overdraw_and_protected_stock(self):
        for amount in (0, -1, 31, 41):
            with self.assertRaises(ValidationError):
                plan_transfer(40, 15, 40, 15, amount, 6, 4)
        self.assertEqual(plan_transfer(40, 15, 40, 15, 30, 6, 4), (10, 45))

    def test_reject_stale_source_or_destination(self):
        with self.assertRaises(ValidationError):
            plan_transfer(39, 15, 40, 15, 10, 0, 0)
        with self.assertRaises(ValidationError):
            plan_transfer(40, 16, 40, 15, 10, 0, 0)

    def test_validate_whole_numbers(self):
        self.assertEqual(whole_number('10', 'quantity'), 10)
        self.assertEqual(whole_number(0, 'quantity', minimum=0), 0)
        for value in (None, True, 0, -1, 2.5, '1.0', 'abc'):
            with self.assertRaises(ValidationError):
                whole_number(value, 'quantity')

    def test_options_and_invalid_allocations(self):
        stock = SimpleNamespace(pk=1, variant_id=None, variant=None, warehouse='',
                                current_stock=50, reserved_stock=5, damaged_stock=2, branch_id=1)
        rack = SimpleNamespace(branch_id=1, rack_code='A1', rack_name='Rack A', is_active=True)
        row = SimpleNamespace(rack_id=1, rack=rack, quantity=40)
        result = stock_options(stock, [row])
        self.assertEqual(result['allocations'][0]['available_quantity'], 33)
        self.assertEqual(result['unallocated_available'], 3)
        self.assertFalse(result['allocation_invalid'])
        row.quantity = 51
        result = stock_options(stock, [row])
        self.assertTrue(result['allocation_invalid'])
        self.assertEqual(result['allocations'][0]['available_quantity'], 0)
        row.quantity = 40
        rack.branch_id = 2
        self.assertTrue(stock_options(stock, [row])['allocation_invalid'])
