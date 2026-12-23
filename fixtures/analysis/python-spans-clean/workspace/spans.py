def summarize(spans):
    """Count runs and covered ticks in the union of inclusive spans."""
    runs = ticks = 0
    end = None
    for lo, hi in sorted(spans):
        if end is None or lo > end + 1:
            runs += 1
            ticks += hi - lo + 1
            end = hi
        elif hi > end:
            ticks += hi - end
            end = hi
    return f"{runs}/{ticks}"


if __name__ == "__main__":
    probes = {
        "nested": [(5, 5), (1, 7), (6, 8)],
        "touch": [(-1, -1), (0, 1), (3, 3)],
        "repeat": [(0, 0), (0, 0)],
        "idle": [],
    }
    for label, spans in probes.items():
        print(f"{label}={summarize(spans)}")
