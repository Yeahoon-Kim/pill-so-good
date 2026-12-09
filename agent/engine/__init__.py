# Copied unchanged from supplement-partner (same author, MIT license).
# Source: 2026-10_supplements-info/src/supplement_checker/engine/__init__.py
# Commit: f2c8a5d8a5981bea3280004e9f15dca264f54a65
"""Judgement engine: the same input always gives the same output. No LLM, no network.

It reads data/kb.sqlite (built by supplement_checker.kb.build) and answers for one person and one list of products.
"""
