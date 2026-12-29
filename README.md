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

Then open http://localhost:8000. The API reference is at http://localhost:8000/docs.

## Run it on AWS

[ADR 5](docs/adr/0005-aws-setup.md) explains the design. In AWS CloudShell (Mumbai):

    git clone https://github.com/Sagaraher01/devflow-ai && cd devflow-ai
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

## Status

In development. The AWS setup is written and checked but was not deployed yet. The local setup uses a stand-in for Amazon SQS.

The browser tests also need `E2E=1` and `playwright install chromium`.
Search quality in the handbook: `PYTHONPATH=src python evals/retrieval.py`.
