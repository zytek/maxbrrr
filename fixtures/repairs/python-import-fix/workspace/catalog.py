def apply_batch(stock, audit, rows):
    count = 0
    for sku, quantity in rows:
        count += 1
        if not isinstance(quantity, int) or quantity < 0:
            raise ValueError(f"row {count}")
        stock[sku] = quantity
        audit.append((sku, quantity))
    return count
