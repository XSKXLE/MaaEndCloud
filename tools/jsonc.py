"""Read upstream task JSON with comments and trailing commas, preserving strings."""

import json


def loads(source):
    clean = list(source)
    index = 0
    quoted = False
    while index < len(source):
        char = source[index]
        if quoted:
            if char == "\\":
                index += 2
                continue
            if char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif source.startswith("//", index):
            end = source.find("\n", index)
            end = len(source) if end < 0 else end
            clean[index:end] = " " * (end - index)
            index = end
            continue
        elif source.startswith("/*", index):
            end = source.find("*/", index + 2)
            if end < 0:
                raise ValueError("Unterminated JSON comment")
            end += 2
            clean[index:end] = ["\n" if c == "\n" else " " for c in source[index:end]]
            index = end
            continue
        index += 1
    source = "".join(clean)
    quoted = False
    index = 0
    while index < len(source):
        char = source[index]
        if quoted:
            if char == "\\":
                index += 2
                continue
            if char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == ',':
            following = index + 1
            while following < len(source) and source[following].isspace():
                following += 1
            if following < len(source) and source[following] in "}]":
                clean[index] = " "
        index += 1
    return json.loads("".join(clean))
