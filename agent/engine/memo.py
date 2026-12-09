# Copied unchanged from supplement-partner (same author, MIT license).
# Source: 2026-10_supplements-info/src/supplement_checker/engine/memo.py
# Commit: f2c8a5d8a5981bea3280004e9f15dca264f54a65
"""Reuse of read-only knowledge-base lookups inside one request (decisions #128).

Suggestions run check() hundreds of times (the safety gate) and every run asks the knowledge base the same things:
the person's upper limits and reference intakes, an ingredient's medicine cautions, a product's ingredient rows.
Inside `with lookups():` each such answer is fetched once and reused; outside it nothing is kept, so a plain call
behaves exactly as before and nothing outlives the request (the knowledge base can be rebuilt between requests).
"""
from contextlib import contextmanager
from contextvars import ContextVar

_cache: ContextVar[dict | None] = ContextVar("lookup_cache", default=None)


@contextmanager
def lookups():
    """Keep lookups for the duration of the block. Nested blocks share the outer one."""
    if _cache.get() is not None:
        yield
        return
    token = _cache.set({})
    try:
        yield
    finally:
        _cache.reset(token)


def memo(db, key: tuple, compute):
    """compute() once per (connection, key) inside a lookups() block; every call outside one. Callers must not
    change what is returned."""
    cache = _cache.get()
    if cache is None:
        return compute()
    key = (id(db), *key)
    if key not in cache:
        cache[key] = compute()
    return cache[key]
