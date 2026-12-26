import json
import sys
from itertools import islice


def pages(stream, size):
    source = iter(stream)
    while True:
        batch = list(islice(source, size))
        if not batch:
            break
        yield batch
        if next(source, None) is None:
            break


def export(stream, size):
    rows = [json.loads(line) for page in pages(stream, size) for line in page]
    for row in sorted(rows, key=lambda record: record["rank"]):
        print(row["id"])


if __name__ == "__main__":
    export(sys.stdin, int(sys.argv[1]))
