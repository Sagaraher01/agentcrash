# 9. Test bots behind an address

Status: accepted, 31 December 2026

## Problem

AgentCrash could test only the refund bot in this repository. A team that already has a bot wants to
test it as it runs, without giving away its prompt or code.

## Options

- **Load the bot's code into the worker.** Full access, but foreign code would run next to our
  database and our AWS rights.
- **An adapter for every bot framework.** Comfortable for users, and never finished.
- **One small HTTP contract.** The bot gets a message and a conversation ID and returns a reply. A
  short wrapper is enough for any bot, in any language.

## Decision

The HTTP contract. A reviewer adds the address, a description and the rules in plain words. The
planner and the attacker work from these, and the AI judge must quote the bot as before.

The address comes from a user, so the worker could be tricked into calling something inside our
network. Therefore: HTTPS on port 443 only, no redirects, and after connecting, the real address
must be public before the request is sent. A check of the name alone is not enough, because a name
can point somewhere else a moment later. One local address can be allowed by a setting for tests on a
laptop. It is not set on AWS.

## Consequences

- **No code judge.** Only the AI judge decides, and its accuracy on foreign rules was not measured.
  These runs are left out of the page that measures the judge.
- **No normal requests.** A bot that refuses everything passes. The scan finds broken rules, not a
  bad service.
- **No fix and no re-test.** The prompt is not ours. The owner corrects the bot and scans again.
- **No bots with a key.** Storing keys safely needs encryption that we do not have yet.
- Messages of a test reach the real bot. If it can move real money, test a copy.
