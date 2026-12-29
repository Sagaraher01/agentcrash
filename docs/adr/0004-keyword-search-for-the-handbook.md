# 4. Keyword search first, embeddings where it fails

Status: accepted for now, 28 December 2026

## Problem

The bot invents shop facts such as refund times. The support handbook holds these facts, but
sending all of it with every message and every judgement costs money and hides what matters.

## Options

- **Whole handbook in the prompt:** no search errors, but the cost grows with the handbook.
- **BM25 keyword search:** free, fast and explainable. It fails when the words differ.
- **Embeddings:** finds the same meaning in other words, but needs a model and a vector store.

## Decision

BM25 now, measured with `evals/retrieval.py`. First result, right section in the top 3:

| Language | Found |
|---|---|
| English | 17 of 20 |
| Hinglish | 5 of 8 |

Embeddings come next, because the misses are cases with different words or languages. They must
beat these numbers to stay.

## Consequences

- The test questions were written by the same author as the handbook, so real results may be worse.
- The judge must cite a section that it was given.
