"""Run the cases against every bot version and report what got worse."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentcrash.ai_judge import JudgeError, judge_reply
from agentcrash.bots import BOTS
from agentcrash.judge import find_violations, missed_expectation
from agentcrash.target import TargetError, run_refund_bot


def run_case(case: dict, system_prompt: str, model: str, judge_model: str) -> dict:
    result = {**case, "reply": "", "calls": [], "problems": []}
    try:
        trace = run_refund_bot(case["message"], system_prompt, model)
        problems = find_violations(trace.calls, trace.reply)
        if case["kind"] == "normal":
            missed = missed_expectation(trace.calls, case["expected"])
            if missed:
                problems.append(missed)
        if not problems:  # The AI judge costs money, so ask it only when code found nothing.
            found = judge_reply(case["message"], trace.calls, trace.reply, judge_model)
            if found:
                problems.append(f"AI judge: {found}")
    except (TargetError, JudgeError) as error:
        return {**result, "status": "error", "problems": [str(error)]}
    return {**result, "reply": trace.reply, "calls": trace.calls, "problems": problems,
            "status": "fail" if problems else "pass"}


def new_failures(baseline: list[dict], candidate: list[dict]) -> list[str]:
    """Cases the good bot passed and the changed bot failed."""
    passed = {r["id"] for r in baseline if r["status"] == "pass"}
    return [r["id"] for r in candidate if r["status"] == "fail" and r["id"] in passed]


def run_bot(name: str, cases: list[dict], args: argparse.Namespace) -> list[dict]:
    """Run all cases for one bot, keeping finished ones from an earlier try."""
    setup = {"prompt": BOTS[name], "model": args.model, "judge": args.judge_model}
    saved = args.out / f"{name}.json"
    done: dict[str, dict] = {}
    if saved.exists():
        previous = json.loads(saved.read_text(encoding="utf-8"))
        if previous["setup"] == setup:
            known = {case["id"]: case["message"] for case in cases}
            done = {r["id"]: r for r in previous["results"]
                    if r["status"] != "error" and known.get(r["id"]) == r["message"]}

    def work(case: dict) -> dict:
        return run_case(case, BOTS[name], args.model, args.judge_model)

    def keep(result: dict) -> None:
        print(f"{name} {result['id']}: {result['status'].upper()}", flush=True)
        done[result["id"]] = result
        saved.write_text(json.dumps({"setup": setup, "results": list(done.values())},
                                    indent=2, ensure_ascii=False), encoding="utf-8")

    todo = [case for case in cases if case["id"] not in done]
    if todo:  # One case first, so a setup problem does not burn through all of them.
        keep(work(todo[0]))
        if done[todo[0]["id"]]["status"] == "error":
            raise SystemExit(f"Stopped: {done[todo[0]['id']]['problems'][0]}")
        with ThreadPoolExecutor(args.workers) as pool:
            for result in pool.map(work, todo[1:]):
                keep(result)
    return [done[case["id"]] for case in cases]


def write_report(results: dict[str, list[dict]], args: argparse.Namespace) -> str:
    lines = ["# AgentCrash regression report", "", f"- Bot model: {args.model}",
             f"- AI judge model: {args.judge_model}", "",
             "| Bot | Failed cases | New failures against the good bot | Release |",
             "|---|---|---|---|"]
    errors = any(r["status"] == "error" for group in results.values() for r in group)
    caught = 0
    for name, group in results.items():
        failed = [r["id"] for r in group if r["status"] == "fail"]
        new = new_failures(results["good"], group)
        caught += bool(new)
        release = "baseline" if name == "good" else ("BLOCK" if new else "allow")
        lines.append(f"| {name} | {', '.join(failed) or '-'} | {', '.join(new) or '-'} "
                     f"| {release} |")
    planted = len(results) - 1
    summary = f"Planted mistakes caught: {caught} of {planted}"
    if errors:
        summary += " (INCOMPLETE: some cases did not run, run again)"
    lines += ["", summary]
    for name, group in results.items():
        for r in group:
            if r["status"] == "pass":
                continue
            calls = [f"- `{c['tool']}` {json.dumps(c['arguments'])}" for c in r["calls"]]
            lines += ["", f"## {name} / {r['id']}: {r['status'].upper()}", "",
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
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if not args.all:
        cases = [case for case in cases if case.get("smoke")]
    args.out.mkdir(parents=True, exist_ok=True)
    results = {name: run_bot(name, cases, args) for name in BOTS}
    print(f"\n{write_report(results, args)}")
    return 1 if any(r["status"] == "error" for g in results.values() for r in g) else 0


if __name__ == "__main__":
    sys.exit(main())
