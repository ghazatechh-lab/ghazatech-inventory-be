"""Fixed 30-day basis for new regular payroll; historical edits retain their basis."""
from decimal import Decimal, ROUND_HALF_UP

SALARY_CALCULATION_DAYS = Decimal('30')
MONEY = Decimal('0.01')


def employment_payable_limit(month_start, month_end, employment_start):
    if employment_start <= month_start:
        return SALARY_CALCULATION_DAYS
    return min(SALARY_CALCULATION_DAYS, Decimal(max(0, (month_end - employment_start).days + 1)))


def prorated_salary(monthly_salary, payable_days, basis=SALARY_CALCULATION_DAYS):
    basis = Decimal(str(basis))
    if basis <= 0:
        return Decimal('0.00')
    return (Decimal(str(monthly_salary)) * Decimal(str(payable_days)) / basis).quantize(MONEY, rounding=ROUND_HALF_UP)
