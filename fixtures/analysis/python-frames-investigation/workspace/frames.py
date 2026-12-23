def titles(chunks):
    pending = ""
    result = []
    for chunk in chunks:
        pending += chunk.decode("utf-8", errors="replace")
        *complete, pending = pending.split("\n")
        for record in complete:
            if record.startswith("T:"):
                result.append(record[2:].strip())
    return "|".join(result)


if __name__ == "__main__":
    probes = {
        "lobby": [b"T:  caf", b"\xc3\xa9 \n"],
        "train": [b"T: G\xc3", b"\xb6rlitz\nI: 5\n"],
        "boat": [b"T", b": \xe6\xb5\xb7", b"\nT: bay\n"],
        "plane": [b"T: old\nT: pai", b"r\n"],
    }
    for label, chunks in probes.items():
        print(f"{label}={titles(chunks)}")
