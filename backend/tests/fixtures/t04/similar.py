def invoice_total(amount, tax):
    subtotal = amount + tax
    if subtotal > 0:
        return subtotal * 2 + 5
    return subtotal
