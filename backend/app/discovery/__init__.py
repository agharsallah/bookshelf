"""Discover (docs/DISCOVERY.md): a daily digest of new and proven AI papers.

A bounded context in three layers. Imports point inwards only:

    domain/          rules and values, no I/O: interests, papers, scoring, selection
    application/     use cases: collect, rank, write, tune; run lifecycle and schedule
    infrastructure/  source adapters (arXiv, Hugging Face, OpenAlex) and the database

A picked paper leaves this context only by your click, as a `reading_candidates` row.
"""
