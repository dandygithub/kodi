# -*- coding: utf-8 -*-
import hashlib

from .reyhoho_http import USER_AGENT_FIREFOX


def _is_prime(value):
    if value < 2:
        return False
    if value % 2 == 0:
        return value == 2
    divisor = 3
    while divisor * divisor <= value:
        if value % divisor == 0:
            return False
        divisor += 2
    return True


def _next_prime(value):
    candidate = max(2, value)
    while not _is_prime(candidate):
        candidate += 1
    return candidate


def _gz(text, rotate=False):
    length = len(text)
    if length <= 1:
        return text
    prime = _next_prime(length + 1)
    used = [False] * length
    order = []
    pos = 0
    while len(order) < length:
        pos = (pos + 2) % prime
        if pos < length and not used[pos]:
            order.append(pos)
            used[pos] = True
    result = [None] * length
    for index in range(length):
        result[order[index]] = text[index]
    value = ''.join(result)
    if rotate and len(value) > 1:
        value = value[1:] + value[0]
    return value


def _ceil_log2(value):
    bits = 0
    while (1 << bits) < value:
        bits += 1
    return bits


def _gg(text, rotate=False):
    length = len(text)
    if length <= 1:
        return text
    bits = _ceil_log2(length)

    def group(index):
        if index == 0:
            return bits
        count = 0
        while not (index & 1):
            count += 1
            index >>= 1
        return count

    counts = [0] * (bits + 1)
    for index in range(length):
        counts[group(index)] += 1
    chunks = [None] * (bits + 1)
    offset = 0
    for index in range(bits + 1):
        chunks[index] = text[offset:offset + counts[index]]
        offset += counts[index]
    positions = [0] * (bits + 1)
    result = [None] * length
    for index in range(length):
        key = group(index)
        result[index] = chunks[key][positions[key]]
        positions[key] += 1
    value = ''.join(result)
    if rotate and len(value) > 1:
        value = value[-1] + value[:-1]
    return value


def _gE(text, rotate=False):
    length = len(text)
    if length <= 1:
        return text
    bits = _ceil_log2(length)

    def group(index):
        if index == 0:
            return 0
        count = 0
        while index > 0:
            count += 1
            index >>= 1
        return count

    counts = [0] * (bits + 1)
    for index in range(length):
        counts[group(index)] += 1
    chunks = [None] * (bits + 1)
    offset = 0
    for index in range(bits, -1, -1):
        chunks[index] = text[offset:offset + counts[index]]
        offset += counts[index]
    positions = [0] * (bits + 1)
    result = [None] * length
    for index in range(length):
        key = group(index)
        result[index] = chunks[key][positions[key]]
        positions[key] += 1
    value = ''.join(result)
    if rotate and len(value) > 1:
        value = value[1:] + value[0]
    return value


def compute_borth(viewporti):
    fingerprint = '||'.join([
        USER_AGENT_FIREFOX,
        'Europe/Moscow',
        '1920x1080',
        'en-US',
        '8',
        '8',
        'canvas',
        'webgl',
        '1000',
    ])
    g0 = hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()
    e6 = _gg(_gE(viewporti, False), False)
    return '%s|%s' % (g0, _gz(e6, False))
