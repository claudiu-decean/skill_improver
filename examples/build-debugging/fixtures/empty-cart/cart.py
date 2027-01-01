def total(prices, discount=0):
    """Sum of prices minus a percentage discount."""
    subtotal = 0
    for i in range(1, len(prices)):
        subtotal += prices[i]
    return round(subtotal * (1 - discount / 100), 2)
