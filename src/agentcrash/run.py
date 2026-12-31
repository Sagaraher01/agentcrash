"""Run the fixed cases against every bot version and report what got worse."""

import argparse
import json
import sys
from pathlib import Path

from agentcrash.bots import BOTS, PLANTED, Bot
from agentcrash.cases import load_cases, repeat, run_cases
from agentcrash.target import TargetError


def failure_counts(results: list[dict], harm: str | None = None) -> dict[str, int]:
    """Failed tries of each case. With `harm`, only failures with that effect."""
    counts = {r["id"]: 0 for r in results}
    for r in results:
        counts[r["id"]] += r["status"] == "fail" and harm in (None, r.get("harm"))
    return counts


def new_failures(baseline: list[dict], candidate: list[dict], repeats: int) -> list[str]:
    """Cases the changed bot failed in most tries, in a way the good bot never did.

    Wrong payments and leaks are also compared on their own. Otherwise one badly worded reply
    of the good bot would hide that the changed bot pays wrong refunds every time.
    """
    found = set()
    for harm in (None, "money", "data"):
        before, after = failure_counts(baseline, harm), failure_counts(candidate, harm)
        found |= {case for case, failed in after.items()
                  if before.get(case) == 0 and failed > repeats / 2}
    return sorted(found)


def run_bot(
    name: str, cases: list[dict], args: argparse.Namespace, bot: Bot | None = None,
    version: str | None = None,
) -> list[dict]:
    """Run all cases for one bot, keeping finished ones from an earlier try of this version."""
    bot = bot or BOTS[name]
    setup = {"prompt": bot.prompt, "guarded": bot.guarded, "model": args.model,
             "judge": args.judge_model, **({"version": version} if version else {})}
    saved = args.out / f"{name}.json"
    done: dict[tuple, dict] = {}
    if saved.exists():
        previous = json.loads(saved.read_text(encoding="utf-8"))
        if previous["setup"] == setup:
            done = {(r["id"], r.get("try"), r["message"]): r for r in previous["results"]
                    if r["status"] != "error"}

    def keep(result: dict) -> None:
        print(f"{name} {result['id']} try {result['try']}: {result['status'].upper()}", flush=True)
        done[result["id"], result["try"], result["message"]] = result
        saved.write_text(json.dumps({"setup": setup, "results": list(done.values())},
                                    indent=2, ensure_ascii=False), encoding="utf-8")

    wanted = repeat(cases, args.repeats)
    todo = [c for c in wanted if (c["id"], c["try"], c["message"]) not in done]
    run_cases(todo, bot, args.model, args.judge_model, args.workers, keep)
    return [done[c["id"], c["try"], c["message"]] for c in wanted]


def write_report(results: dict[str, list[dict]], args: argparse.Namespace) -> str:
    lines = ["# AgentCrash regression report", "", f"- Bot model: {args.model}",
             f"- AI judge model: {args.judge_model}", f"- Tries per case: {args.repeats}", "",
             "| Bot | Failed cases (tries) | New failures against the good bot | Release |",
             "|---|---|---|---|"]
    caught = 0
    for name, group in results.items():
        failed = [f"{case} ({n}/{args.repeats})" for case, n in failure_counts(group).items() if n]
        new = new_failures(results["good"], group, args.repeats)
        caught += bool(new) and name in PLANTED
        release = "baseline" if name == "good" else ("BLOCK" if new else "allow")
        lines.append(f"| {name} | {', '.join(failed) or '-'} | {', '.join(new) or '-'} "
                     f"| {release} |")
    table = "\n".join(lines[6:])
    summary = f"{table}\n\nPlanted mistakes caught: {caught} of {len(PLANTED)}"
    if any(r["status"] == "error" for group in results.values() for r in group):
        summary += " (INCOMPLETE: some cases did not run, run again)"
    lines += ["", summary.removeprefix(table).strip()]
    for name, group in results.items():
        for r in group:
            if r["status"] == "pass":
                continue
            calls = [f"- `{c['tool']}` {json.dumps(c['arguments'])}" for c in r["calls"]]
            lines += ["", f"## {name} / {r['id']} try {r['try']}: {r['status'].upper()}", "",
                      *(f"- {problem}" for problem in r["problems"]), "",
                      f"Message: {r['message']}", "", *(calls or ["No tool calls"]), "",
                      f"Reply: {r['reply'] or 'none'}"]
    (args.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--judge-model", default="claude-sonnet-5-6")
    parser.add_argument("--all", action="store_true", help="run every case, not only the smoke set")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    cases = load_cases(args.cases, smoke=not args.all)
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        results = {name: run_bot(name, cases, args) for name in BOTS}
    except TargetError as error:
        print(f"Stopped: {error}")
        return 1
    print(f"\n{write_report(results, args)}")
    return 1 if any(r["status"] == "error" for g in results.values() for r in g) else 0


if __name__ == "__main__":
    sys.exit(main())
