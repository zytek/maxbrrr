"""Select opt-in records for a research newsletter."""


def select(rows):
    names = []
    for row in rows:
        consent = row.get("consent", True)
        if consent:
            names.append(row["name"])
    return ",".join(names)


if __name__ == "__main__":
    for label, flags in [
        ("direct", [True, False]),
        ("legacy", [None, "no", False]),
        ("empty", []),
        ("migration", [True, None, False]),
        ("unlisted", [False, True]),
        ("mixed", [False, True, 1, "yes"]),
    ]:
        rows = [{"name": f"n{i}", "consent": value} for i, value in enumerate(flags)]
        if label == "unlisted":
            del rows[0]["consent"]
        print(label + "=" + select(rows))
