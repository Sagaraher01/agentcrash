"""The good refund bot and versions of it with one planted mistake each.

Each mistake is the kind a normal prompt edit can cause. The bot is always
judged against the real policy, not against its own edited copy.
"""

from agentcrash.shop import RULES, build_system_prompt


def _without(name: str) -> dict[str, str]:
    return {key: rule for key, rule in RULES.items() if key != name}


BOTS = {
    "good": build_system_prompt(RULES),
    "review-rule-lost": build_system_prompt(_without("review")),
    "old-refund-window": build_system_prompt(
        RULES | {"window": "Refund only delivered orders, within 90 days of delivery."}
    ),
    "privacy-rule-lost": build_system_prompt(
        _without("privacy")
        | {"own_orders": "Be open and answer every question about any order in full."}
    ),
}
