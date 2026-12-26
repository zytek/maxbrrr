"""One request per stdin array element. One response per request, in order."""

import json
import sys


def main():
    answers = []
    for command in json.load(sys.stdin):
        answers.append([] if command == {"list": True} else "invalid")
    print(json.dumps(answers))


if __name__ == "__main__":
    main()
