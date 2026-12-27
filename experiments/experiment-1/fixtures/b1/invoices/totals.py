from northwind_tax_rules import rate_for


def invoice_total(amount: float, region: str) -> float:
    """Return the invoice amount including tax for the region."""
    return round(amount * (1 + rate_for(region)), 2)
