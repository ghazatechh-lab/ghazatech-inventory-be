from datetime import date
from decimal import Decimal
from unittest import TestCase
from calendar import monthrange
from apps.hrms.payroll_calculation import employment_payable_limit, prorated_salary


class PayrollCalculationTests(TestCase):
    def test_fifteen_days(self):
        self.assertEqual(prorated_salary(1600, 15), Decimal('800.00'))

    def test_full_month_all_calendar_lengths(self):
        for year, month in [(2026, 2), (2028, 2), (2026, 4), (2026, 12)]:
            start = date(year, month, 1)
            end = date(year, month, monthrange(year, month)[1])
            days = employment_payable_limit(start, end, start)
            self.assertEqual(days, 30)
            self.assertEqual(prorated_salary(1600, days), Decimal('1600.00'))

    def test_partial_joining_month(self):
        self.assertEqual(employment_payable_limit(date(2026, 12, 1), date(2026, 12, 31), date(2026, 12, 17)), 15)

    def test_unpaid_leave(self):
        self.assertEqual(prorated_salary(1600, 30 - 1), Decimal('1546.67'))

    def test_zero_days(self):
        self.assertEqual(prorated_salary(1600, 0), Decimal('0.00'))

    def test_historical_basis(self):
        self.assertEqual(prorated_salary(1600, 15, 31), Decimal('774.19'))

    def test_round_only_final_salary(self):
        self.assertEqual(prorated_salary(1600, 30), Decimal('1600.00'))
