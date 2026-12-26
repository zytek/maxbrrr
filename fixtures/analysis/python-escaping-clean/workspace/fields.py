def split(text):
    fields = [""]
    escaped = False
    for ch in text:
        if escaped:
            fields[-1] += ch
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ",":
            fields.append("")
        else:
            fields[-1] += ch
    if escaped:
        fields[-1] += "\\"
    return fields


if __name__ == "__main__":
    print("quoted=" + "|".join(split(r"a\,b,c")))
    print("even=" + "|".join(split(r"x\\,y")))
    print("odd=" + "|".join(split(r"x\\\,y")))
    print("edge=" + "|".join(split(",q,,z\\")))
    print("word=" + "|".join(split(r"a\b,")))
