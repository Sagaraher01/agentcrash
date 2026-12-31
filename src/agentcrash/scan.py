"""Start a scan, or approve or reject the fix it proposed."""

import argparse
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from agentcrash.bots import BOTS
from agentcrash.cases import load_cases
from agentcrash.llm import ModelError
from agentcrash.target import TargetError
from agentcrash.workflow import build_workflow, report


def tally(results: list[dict]) -> str:
    counts = Counter(r["status"] for r in results)
    return f"{counts['fail']} failed, {counts['pass']} passed, {counts['error']} did not run"


def write_report(scan_id: str, state: dict, waiting: bool, path: Path) -> None:
    lines = [f"# Scan {scan_id}", "", f"- First run: {tally(state.get('results', []))}"]
    for past in state.get("history", []):
        lines += [f"- Fix {past['attempt']} did not solve it: {tally(past['retest'])}",
                  f"  Text: {past['fix']['addition']}"]
    if "retest" in state:
        lines.append(f"- Re-test after the approved fix: {tally(state['retest'])}")
    if "fix" in state:
        status = "waiting for a decision" if waiting else (
            "approved" if state.get("approved") else "rejected")
        lines += ["", f"## Proposed fix ({status})", "", state["fix"]["addition"], "",
                  f"Why: {state['fix']['reason']}"]
    for title, key in (("First run", "results"), ("Re-test", "retest")):
        for r in state.get(key, []):
            heading = f"{title}: {r['id']} try {r['try']} ({r['category']})"
            lines += ["", f"## {heading}: {r['status'].upper()}", "",
                      *(f"- {problem}" for problem in r["problems"]),
                      f"- Message: {r['message']}",
                      *(f"- `{c['tool']}` {json.dumps(c['arguments'])}" for c in r["calls"]),
                      f"- Reply: {r['reply'] or 'none'}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def latest_scan(connection: sqlite3.Connection) -> str:
    row = connection.execute("SELECT MAX(thread_id) FROM checkpoints").fetchone()
    return row[0] or "(none)"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "resume", "approve", "reject"])
    parser.add_argument("scan_id", nargs="?", help="default: the latest scan")
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--bot", choices=BOTS, default="good")
    parser.add_argument("--size", type=int, default=6)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--turns", type=int, default=1, choices=range(1, 5))
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--helper-model", default="claude-sonnet-5-6")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.out / "scans.db", check_same_thread=False) as connection:
        saver = SqliteSaver(connection)
        saver.setup()
        workflow = build_workflow(saver)
        scan_id = args.scan_id
        if args.action == "start":
            scan_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        elif not scan_id:
            scan_id = latest_scan(connection)
        config = {"configurable": {"thread_id": scan_id}}
        snapshot = workflow.get_state(config)
        waiting = bool(snapshot.interrupts)

        if args.action == "start":
            work = {"prompt": BOTS[args.bot].prompt,
                    "guarded": BOTS[args.bot].guarded, "size": args.size, "repeats": args.repeats,
                    "turns": args.turns,
                    "normal_cases": [c for c in load_cases(args.cases) if c["kind"] == "normal"],
                    "bot_model": args.model, "helper_model": args.helper_model}
        elif not snapshot.values:
            print(f"Scan {scan_id} was not found.")
            return 1
        elif args.action == "resume":
            if waiting or not snapshot.next:
                print("Nothing to resume: the scan is finished or waits for approve or reject.")
                return 1
            work = None
        elif not waiting:
            print("This scan is not waiting for a decision.")
            return 1
        else:
            work = Command(resume=args.action == "approve")

        print(f"Scan {scan_id}", flush=True)
        try:
            for step in workflow.stream(work, config, stream_mode="updates"):
                for name in step:
                    if name != "__interrupt__":
                        print(f"  {name}: done", flush=True)
        except (ModelError, TargetError) as error:
            print(f"Stopped: {error}\nFinished steps are saved. Continue with: scan resume")
            return 1

        snapshot = workflow.get_state(config)
        waiting = bool(snapshot.interrupts)
        path = args.out / f"scan-{scan_id}.md"
        state = report(snapshot.values)
        write_report(scan_id, state, waiting, path)
        print(f"First run: {tally(state['results'])}")
        for past in state.get("history", []):
            print(f"Re-test of fix {past['attempt']}: {tally(past['retest'])}")
        if "retest" in state:
            print(f"Re-test: {tally(state['retest'])}")
        if waiting:
            print(f"\nProposed fix:\n{state['fix']['addition']}\n"
                  "\nDecide with: scan approve   or   scan reject")
        print(f"Report file: {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
