def __scan_str(s, pos) -> bytes:
    if s[pos] == ord('\\'):
        if s[pos+1] == ord('\\'):
            return b'\\', pos+2
        if s[pos+1] == ord('t'):
            return b'\t', pos+2
        if s[pos+1] == ord('n'):
            return b'\n', pos+2
        if s[pos+1] == ord('\''):
            return b'\'', pos+2
        if s[pos+1] == ord('\"'):
            return b'\"', pos+2
        if s[pos+1] == ord('x'):
            return bytes([int(s[pos+2:pos+4], base=16)]), pos+4
        assert False
    return bytes([s[pos]]), pos+1


def parse_char(src: str) -> int:
    assert len(src) >= 2 and src[0] == "'" and src[-1] == "'"
    text = src.encode()[1:-1]
    ch, pos = __scan_str(text, 0)
    assert pos == len(text), f'bad char {src}'
    return ord(ch)


def parse_str(src: str) -> bytes:
    assert len(src) >= 2 and src[0] == '"' and src[-1] == '"'
    text = src.encode()[1:-1]
    res, pos = b'', 0
    while pos < len(text):
        ch, pos = __scan_str(text, pos)
        res += ch
    return res
