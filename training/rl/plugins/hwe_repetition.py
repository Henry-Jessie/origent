"""MiMo's per-generation token repetition detector.

Adapted from XiaomiMiMo/uni-agent c63e0b01, uni_agent/framework/framework.py.
Apache-2.0; license: licenses/uni-agent-APACHE-2.0.txt.
Default thresholds and detection rule are retained. Single-token n-grams use
their token values directly; unrelated framework code is omitted.
"""

import numpy as np


_HASH_BASE = np.uint64(1099511628211)
_HASH_BASE_INV = np.uint64(pow(int(_HASH_BASE), -1, 1 << 64))


def _rolling_ngram_hashes(token_ids, ngram_size):
    """64-bit polynomial hashes, wrapping modulo 2**64."""
    n = int(ngram_size)
    tokens = np.asarray(token_ids, dtype=np.uint64) + np.uint64(1)
    count = tokens.shape[0] - n + 1
    if count <= 0:
        return np.empty(0, dtype=np.uint64)
    if n == 1:
        return tokens
    with np.errstate(over="ignore"):
        inv_powers = np.cumprod(np.full(tokens.shape[0], _HASH_BASE_INV, dtype=np.uint64))
        inv_powers = np.concatenate([np.ones(1, dtype=np.uint64), inv_powers[:-1]])
        prefix = np.concatenate([np.zeros(1, dtype=np.uint64), np.cumsum(tokens * inv_powers, dtype=np.uint64)])
        powers = np.cumprod(np.full(tokens.shape[0], _HASH_BASE, dtype=np.uint64))
        scale = powers[n - 2:n - 2 + count]
        return (prefix[n:n + count] - prefix[:count]) * scale


def repetition_first_hit(token_ids, *, ngram_size=300, window_size=8300,
                         min_content_length=16384, min_repeat=15):
    """Return the first hit's exclusive token end, or -1.

    The length gate applies to the whole generation. Once eligible, scan from
    its beginning. Overlapping n-grams count, as in the reference implementation.
    """
    if len(token_ids) < min_content_length or len(token_ids) < ngram_size:
        return -1
    if min_repeat <= 1:
        return ngram_size
    hashes = _rolling_ngram_hashes(token_ids, ngram_size)
    order = np.argsort(hashes, kind="stable")
    sorted_hashes = hashes[order]
    positions = order.astype(np.int64)
    lag = min_repeat - 1
    if positions.shape[0] <= lag:
        return -1
    same = sorted_hashes[lag:] == sorted_hashes[:-lag]
    within = (positions[lag:] - positions[:-lag]) <= window_size - ngram_size
    candidates = positions[lag:][same & within]
    return int(candidates.min()) + ngram_size if candidates.size else -1
