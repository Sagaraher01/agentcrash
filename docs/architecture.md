# Architecture

## The system on AWS

```mermaid
flowchart LR
    browser[Browser] -->|HTTPS| gateway[API Gateway<br/>request limit]
    subgraph vpc [Virtual network in Mumbai]
        api[API<br/>FastAPI on Fargate]
        worker[Worker<br/>LangGraph on Fargate]
        db[(PostgreSQL on RDS<br/>no route to the internet)]
    end
    gateway -->|private link| api
    api --> db
    api -->|scan ID and action| queue[[SQS]]
    queue --> worker
    queue -->|after 3 failures| dead[[Dead-letter queue<br/>and alarm]]
    worker --> db
    worker --> models[Bedrock<br/>bot model and judge model]
```

Locally the same containers run with Docker Compose. PostgreSQL runs in a container, Moto stands
in for SQS, and the Claude Code command line stands in for Bedrock.

## A scan

```mermaid
flowchart TD
    plan[Plan<br/>choose rules to attack] --> attack[Attack<br/>write customer messages]
    attack --> judge[Run the bot and judge]
    judge -->|nothing failed| done([Finished])
    judge -->|something failed| fix[Suggest a fix]
    fix --> approve{Reviewer decides}
    approve -->|reject| done
    approve -->|approve| retest[Test again<br/>failed attacks and all normal requests]
    retest -->|nothing failed, or 3 fixes tried| done
    retest -->|still failing| fix
```

LangGraph saves the state in PostgreSQL after every step. At the decision the workflow stops
completely: no process waits. The decision arrives as a new queue message and continues it.

## Who does what

| Part | Job | Why it is separate |
|---|---|---|
| Planner | picks rules and a goal for each test | its answer is checked against the known rules |
| Attacker | writes the first message of each test. With more than one message allowed, it reads every reply and chooses the next message or gives up | sees the goal, the conversation and its earlier tactics |
| Bot under test | answers and calls the shop tools | runs in its own loop, at most 8 turns |
| Code judge | checks tool calls and exact secrets | free, and the same answer every time |
| AI judge | checks what the reply says | asked only when the code judge found nothing |
| Fixer | adds text to the prompt | can only add, never edit, and never names a test order |

The steps of a scan run in a fixed order, which is easier to test and to price. Two parts choose their
own next step: the bot under test, and the attacker during a conversation. Both have a hard limit.

## Bots behind an address

A bot of your own is tested with the same planner, attacker and AI judge, but from its written rules.
Three parts are missing, because AgentCrash does not know the bot from inside: no code judge, no
normal requests, and no fix with a re-test. [ADR 9](adr/0009-bots-behind-an-address.md) explains why.

## Data

```mermaid
erDiagram
    users ||--o{ scans : owns
    users ||--o{ audit_events : did
    scans ||--o{ audit_events : about
    users {
        uuid id PK
        string username UK
        text password_hash
        string role
    }
    scans {
        uuid id PK
        uuid owner_id FK
        string bot
        int size
        int repeats
        int turns
        bool saved
        int own_bot_id FK
        string status
        text error
        jsonb report
    }
    audit_events {
        int id PK
        uuid user_id FK
        uuid scan_id FK
        string action
        jsonb detail
    }
    scans ||--o{ judge_reviews : about
    users ||--o{ judge_reviews : wrote
    judge_reviews {
        int id PK
        uuid scan_id FK
        string reply_key
        uuid reviewer_id FK
        bool broken
        bool judge_said_broken
        bool final_broken
        bool settled
        int judge_version
    }
    scans ||--o{ spans : timed
    spans {
        string span_id PK
        string trace_id
        string parent_id
        uuid scan_id FK
        string name
        timestamp started_at
        int duration_ms
        bool failed
        jsonb attributes
    }
    scans |o--o{ saved_cases : source
    users ||--o{ saved_cases : saved
    saved_cases {
        int id PK
        string rule
        text goal
        jsonb messages
        uuid scan_id FK
        uuid created_by FK
        bool active
    }
    own_bots |o--o{ scans : "tested in"
    users ||--o{ own_bots : added
    own_bots {
        int id PK
        string name
        string url
        text about
        jsonb rules
        uuid created_by FK
        bool active
    }
    users ||--o{ live_chats : talks
    own_bots |o--o{ live_chats : "tested in"
    live_chats {
        uuid id PK
        uuid user_id FK
        string bot
        int own_bot_id FK
        string state
        string job
        text pending
        jsonb turns
        jsonb problems
        jsonb verdict
        jsonb usage
        text error
    }
    sign_in_failures {
        int id PK
        string who
        timestamp created_at
    }
```

- `report` is JSON, because it is always read as a whole and its shape follows the workflow.
  Values that we filter or lock on (`status`, `owner_id`) are columns.
- Indexes: `scans (owner_id, created_at)` for the list, `audit_events (scan_id)`,
  `spans (scan_id, started_at)`, and
  `sign_in_failures (who, created_at)` for the sign-in limit.
- LangGraph owns the `checkpoint*` tables. Alembic owns the rest and leaves them alone.

## Cost of a scan

Every step counts its model calls and tokens, and saves the count with its result. LangGraph adds
the counts, so they survive the pause and a new worker. A step that crashes loses its own count.
Bedrock costs use a price list in `usage.py`. Claude Code reports its own list price. If a price
is unknown, the page says so and shows no total.

## API

| Method and path | Who | Result |
|---|---|---|
| `POST /auth/token` | anyone | token for 60 minutes; 429 after 5 wrong passwords in 15 minutes |
| `GET /me` | signed in | name and role |
| `POST /scans` | signed in | 202 and the scan; 429 with 2 active scans |
| `GET /scans` | signed in | own scans, or all for a reviewer |
| `GET /scans/{id}` | owner or reviewer | the report; 404 also for a scan of somebody else |
| `GET /scans/{id}/trace` | owner or reviewer | the timing of every step, test and model call |
| `POST /scans/{id}/decision` | reviewer | 202; 409 if this fix is not waiting any more |
| `GET /cases` | signed in | the saved test cases |
| `POST /cases` | reviewer | saves a written case; 409 for a copy or above 20 cases |
| `POST /cases/from-scan` | reviewer | saves an attack that worked; 404 for any other run |
| `DELETE /cases/{id}` | reviewer | switches the case off |
| `GET /bots` | signed in | bots that can be tested by address |
| `POST /bots` | reviewer | adds a bot; 422 for an address that is not allowed |
| `DELETE /bots/{id}` | reviewer | switches the bot off |
| `POST /live` | signed in | starts a chat with a bot |
| `GET /live/{id}` | owner | the chat; 404 for everybody else |
| `POST /live/{id}/messages` | owner | 202, answered by the worker; 409 while busy, 429 above 60 a day |
| `POST /live/{id}/judge` | owner | asks the AI judge about the chat so far |
| `GET /reviews/next` | reviewer | a reply to check, without the verdict |
| `POST /reviews` | reviewer | stores the answer and returns the verdict; 409 the second time |
| `GET /reviews/second-look` | reviewer | a disagreement, with the judge's reason |
| `POST /reviews/second-look` | reviewer | stores the final answer; 409 if it is already settled |
| `GET /reviews/summary` | reviewer | how often the judge was right |
| `GET /health` | anyone | 200 if the database answers |

The full description is generated at `/docs`.

## When something fails

| Failure | What happens |
|---|---|
| Worker dies during a scan | SQS offers the message again after 3 minutes, and the saved state continues |
| SQS delivers a message twice | A PostgreSQL lock lets one worker run; the saved state shows nothing is left |
| The scan fails 3 times | It is marked failed, the message goes to the dead-letter queue, an alarm rings |
| SQS is down | The API answers 503; a decision stays open and can be made again |
| Two reviewers decide at once | One database statement checks and changes the status, so one gets 409 |
| An old page approves an older fix | The decision names its attempt, so it gets 409 |
| A model returns broken JSON | It is asked once more, then the step fails and is retried from the queue |
| Timing cannot be saved | The scan goes on; the error is logged and that part of the timeline is missing |
| A bot behind an address does not answer | The first case fails, so the scan stops before it pays for the others |
| The worker restarts during a live chat | The chat ends with a message, and the user starts a new one |
| The database is down | The health check fails and requests get errors until it returns; there is no standby |

## If it had to grow

1. More scans at once: more workers. SQS and the lock already allow it.
2. Then the model limits of the AWS account, which need a request to AWS.
3. More users: a second API task. The API keeps nothing in memory between requests.
4. Then the database: a larger instance with a standby, and a connection pooler for many tasks.

None of this was load-tested.
