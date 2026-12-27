from invoices.totals import invoice_total


def test_total_includes_regional_tax():
    assert invoice_total(100, "MH") == 118.0


def test_total_is_rounded():
    assert invoice_total(99.99, "KA") == 117.99
