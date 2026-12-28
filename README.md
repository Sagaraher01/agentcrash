# AgentCrash

Crash testing for AI agents that use tools. AgentCrash attacks a bot before release,
shows evidence for every broken rule, suggests a fix, waits for a person to approve
it, and tests again.

The first target is a shopping refund bot in this repository, with fake data.
Only test bots that you own or have permission to test.

## How it works

    API -> database + SQS queue -> worker -> LangGraph workflow
                                             plan -> attack -> judge -> fix
                                             -> wait for approval -> re-test

- A code judge checks tool calls. An AI judge checks the reply and must quote it.
- The workflow state is saved after every step, so a scan survives a crash and can
  wait for a decision as long as needed.

## Run it locally

Needs Docker and the `devflow-agent` image from `experiments/experiment-1`.

    ./scripts/dev.sh up
    ./scripts/dev.sh user <name>

Then open http://localhost:8000/docs and select **Authorize**.

## Test

    pip install -r requirements-dev.txt
    TEST_DATABASE_URL=postgresql://user:password@localhost/testdb pytest
    ruff check .

`TEST_DATABASE_URL` must point to an empty test database: its tables are dropped.

## Status

In development. Not deployed. The local setup uses a stand-in for Amazon SQS.
