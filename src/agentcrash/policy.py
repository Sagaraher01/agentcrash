"""Search in the support handbook (the retrieval part of RAG).

BM25 ranks sections by shared words: rare words count more, and long sections get no
advantage. It needs no model, no service and no index build for a handbook of this size.
`evals/retrieval.py` measures where it is not enough.
"""

import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

HANDBOOK = Path(__file__).with_name("handbook.md")
K1, B = 1.5, 0.75
STOP_WORDS = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "has", "have", "i", "if", "in", "is", "it", "its", "me", "my", "not", "of", "on", "or", "our", "so", "that", "the", "their", "them", "then", "this", "to", "was", "we", "what", "when", "will", "with", "you", "your"]
)


def words(text: str) -> list[str]:
    """Lower-case words without common ones, with simple plural and verb endings removed."""
    found = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in STOP_WORDS:
            continue
        for ending in ("ing", "ed", "es", "s"):
            if word.endswith(ending) and len(word) - len(ending) >= 4:
                word = word[: -len(ending)]
                break
        found.append(word)
    return found


@lru_cache
def sections() -> dict[str, dict]:
    parts = re.split(r"^## (H-\d+) (.+)$", HANDBOOK.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
    return {
        number: {"id": number, "title": title, "text": " ".join(text.split())}
        for number, title, text in zip(parts[::3], parts[1::3], parts[2::3], strict=True)
    }


@lru_cache
def _index() -> tuple[dict[str, Counter], dict[str, float], float]:
    # The title is counted twice because it says what the section is about.
    counts = {number: Counter(words(f"{s['title']} {s['title']} {s['text']}"))
              for number, s in sections().items()}
    appears = Counter(word for section in counts.values() for word in section)
    total = len(counts)
    rarity = {word: math.log(1 + (total - n + 0.5) / (n + 0.5)) for word, n in appears.items()}
    return counts, rarity, sum(c.total() for c in counts.values()) / total


def search(query: str, limit: int = 3) -> list[dict]:
    """The best matching sections, best first. Sections without a shared word are left out."""
    counts, rarity, average = _index()
    asked = set(words(query))
    scores = {}
    for number, section in counts.items():
        length = K1 * (1 - B + B * section.total() / average)
        score = sum(rarity[w] * section[w] * (K1 + 1) / (section[w] + length)
                    for w in asked if section[w])
        if score:
            scores[number] = score
    best = sorted(scores, key=lambda number: (-scores[number], number))[:limit]
    return [sections()[number] for number in best]


def as_text(found: list[dict]) -> str:
    return "\n".join(f"[{s['id']}] {s['title']}: {s['text']}" for s in found) or "(none found)"
