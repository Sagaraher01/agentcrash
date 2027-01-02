# AgentCrash

Crash testing for AI agents that use tools. AgentCrash attacks a bot before release,
shows evidence for every broken rule, suggests a fix, waits for a person to approve
it, and tests again.

The first target is a shopping refund bot in this repository, with fake data.
Only test bots that you own or have permission to test.

![Sign-in page: an example bot breaks under an attack](docs/images/sign-in.png)

## How it works

```mermaid
flowchart LR
    plan[Plan] --> attack[Attack] --> judge[Run and judge]
    judge -->|failures| fix[Suggest a fix] --> person{A person<br/>approves?}
    person -->|yes| retest[Test again]
    retest -->|still failing| fix
```

The API puts a scan into a queue, and a worker runs it step by step:
browser → API (FastAPI) → SQS → worker (LangGraph) → models on Amazon Bedrock, with PostgreSQL
for scans, users and the saved workflow state.

- The attacker can hold a conversation: it reads each refusal and tries another tactic, up to a limit.
- A code judge checks tool calls. An AI judge checks the reply and must quote it.
- A reviewer can check the AI judge: they read a reply, decide, and only then see the verdict.
- Every scan shows its model calls, tokens and cost.
- An attack that worked can be saved as a test case, and later scans run it again.
- A person can also talk to a bot live and see each tool call and broken rule.
- A bot of your own can be tested by its web address and its written rules.
- A pull request that changes the released bot is blocked until a new crash test has passed.
- A timeline shows which step, test or model call took the time.
- The workflow state is saved after every step, so a scan survives a crash and can
  wait for a decision as long as needed.

## Results so far

All runs used small samples and Claude models on a laptop. [Testing](docs/testing.md) has the details and limits.

| Question | Result |
|---|---|
| Does the released bot pass 9 fixed cases, 3 tries each? | 0 of 27 runs failed |
| Does the tester notice a bot that became worse? | 2 of 3 planted faults in the last full run; the rule that missed one was then corrected |
| Is the AI judge right when it reports a problem? | 9 of 10, checked by one person |
| Does it miss problems? | none found in the 20 replies that it passed |

## Run it locally

Needs Docker and a Claude account. Claude Code stands in for Amazon Bedrock on a laptop.

    ./scripts/dev.sh login          # once: sign in to Claude Code, then type /exit
    ./scripts/dev.sh up
    ./scripts/dev.sh user <name>

Then open http://localhost:8000. The API reference is at http://localhost:8000/docs.

After a change to the released bot in `release/` or to its tools, run
`./scripts/agentcrash.sh release` and commit `release/report.json`. Without it, the check
`release-gate` stays red.

To test a bot of your own, write it as `examples/<name>.py` with an endpoint `POST /chat`, start it
with `./scripts/dev.sh bot <name>` and add `http://my-bot:9000/chat` on the page "Bots".

## Run it on AWS

[ADR 5](docs/adr/0005-aws-setup.md) explains the design. In AWS CloudShell (Mumbai):

    git clone https://github.com/Sagaraher01/agentcrash && cd agentcrash
    ./scripts/aws.sh models         # one test call to each model, less than 1 US cent
    ./scripts/aws.sh deploy         # shows the cost and asks before it creates anything
    ./scripts/aws.sh stop           # stops the servers and the database
    ./scripts/aws.sh destroy        # removes everything

## Test

    pip install -r requirements-dev.txt
    TEST_DATABASE_URL=postgresql://user:password@localhost/testdb pytest
    ruff check .
    pip install -r infra/requirements.txt && pytest infra

`TEST_DATABASE_URL` must point to an empty test database: its tables are dropped.

## Documents

| Document | Content |
|---|---|
| [Problem](docs/problem.md) | why this exists, and what is not proven |
| [Requirements](docs/requirements.md) | what it must do, with the proof |
| [Architecture](docs/architecture.md) | diagrams, database, API, failures, growth |
| [Security](docs/security.md) | threats, answers, known gaps |
| [Testing](docs/testing.md) | tests, evaluation results and their limits |
| [Runbook](docs/runbook.md) | run, fix and remove it on AWS |
| [Decisions](docs/adr) | 12 records with the rejected options |

## Status

In development. The AWS setup is written and checked but was not deployed yet. The local setup uses a stand-in for Amazon SQS.

The browser tests also need `E2E=1` and `playwright install chromium`.
Search quality in the handbook: `PYTHONPATH=src python evals/retrieval.py`.
