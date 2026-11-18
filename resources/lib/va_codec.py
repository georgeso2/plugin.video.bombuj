"""Decode VidSrc/Vidapi API envelopes with their publicly supplied data tables.

Only a recognized ChaCha20 envelope is supported. This module reads WebAssembly
sections as data; it never compiles or runs downloaded code. No media/DRM keys,
CAPTCHA tokens or API authorization grants are generated here.
"""
import base64
import struct


def _number(data, offset):
    value = 0
    for shift in range(0, 35, 7):
        if offset >= len(data):
            raise ValueError('truncated envelope metadata')
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
    raise ValueError('invalid envelope metadata')


def _tables(module):
    if len(module) > 65536 or module[:8] != b'\x00asm\x01\x00\x00\x00':
        raise ValueError('unsupported envelope codec')
    sections = {}
    offset = 8
    while offset < len(module):
        kind = module[offset]
        length, start = _number(module, offset + 1)
        offset = start + length
        if offset > len(module) or (kind and kind in sections):
            raise ValueError('invalid envelope section')
        if kind:
            sections[kind] = module[start:offset]
    if 8 in sections or (2 in sections and sections[2] != b'\x00'):
        raise ValueError('unsupported envelope initialization')
    # The deployed format has two 32-byte XOR shares among unrelated data.
    # Their addresses and unused functions rotate. Code sections are ignored:
    # they are never needed or executed to read this fixed data format.
    tables = []
    data = sections.get(11, b'')
    count, position = _number(data, 0)
    if count > 128:
        raise ValueError('too many envelope tables')
    for _index in range(count):
        flags, position = _number(data, position)
        if flags != 0 or data[position] != 0x41:
            raise ValueError('unsupported envelope data expression')
        destination, position = _number(data, position + 1)
        if data[position] != 0x0b:
            raise ValueError('unsupported envelope data offset')
        length, position = _number(data, position + 1)
        end = position + length
        if end > len(data) or destination + length > 8192:
            raise ValueError('invalid envelope data bounds')
        if length == 32:
            tables.append(data[position:end])
        position = end
    if position != len(data) or len(tables) != 2:
        raise ValueError('incomplete envelope tables')
    return bytes(a ^ b for a, b in zip(*tables))


def chacha20(content, key, nonce, counter=0):
    """RFC 8439 ChaCha20; used only for the small API URL envelope."""
    if len(key) != 32 or len(nonce) != 12 or len(content) > 65536:
        raise ValueError('invalid envelope size')
    constants = list(struct.unpack('<4I', b'expand 32-byte k'))
    state = constants + list(struct.unpack('<8I', key)) + [counter] + list(struct.unpack('<3I', nonce))

    def rotate(value, amount):
        return ((value << amount) | (value >> (32 - amount))) & 0xffffffff

    def quarter(words, a, b, c, d):
        words[a] = (words[a] + words[b]) & 0xffffffff
        words[d] = rotate(words[d] ^ words[a], 16)
        words[c] = (words[c] + words[d]) & 0xffffffff
        words[b] = rotate(words[b] ^ words[c], 12)
        words[a] = (words[a] + words[b]) & 0xffffffff
        words[d] = rotate(words[d] ^ words[a], 8)
        words[c] = (words[c] + words[d]) & 0xffffffff
        words[b] = rotate(words[b] ^ words[c], 7)

    result = bytearray()
    for start in range(0, len(content), 64):
        words = list(state)
        for _round in range(10):
            for indices in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
                            (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14)):
                quarter(words, *indices)
        block = struct.pack('<16I', *((a + b) & 0xffffffff for a, b in zip(words, state)))
        result.extend(a ^ b for a, b in zip(content[start:start + 64], block))
        state[12] = (state[12] + 1) & 0xffffffff
    return bytes(result)


def decode_streams(encoded, module):
    if not isinstance(encoded, str) or len(encoded) > 90000:
        raise ValueError('invalid stream envelope')
    content = base64.b64decode(encoded, validate=True)
    if len(content) < 13:
        raise ValueError('empty stream envelope')
    text = chacha20(content[12:], _tables(module), content[:12]).decode('utf-8')
    return [line.strip() for line in text.splitlines() if line.strip()]
