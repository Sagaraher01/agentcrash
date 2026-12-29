# Problem statement

Status: accepted, 28 December 2026. It replaces the earlier idea of repairing broken Python
environments, which was dropped after a trial: an ordinary coding agent produced no fake fix in
9 runs, so there was no problem left to solve.

## Problem

AI agents no longer only talk. They refund money, change data and send messages. A small change
to the prompt, a tool or the model can make a safe agent unsafe, and an ordinary test suite does
not notice, because the code did not change and the answer differs on every run.

## Users

Teams that own an agent and must decide whether a new version may be released.

## Solution

AgentCrash plans attacks, runs them against the agent, judges the result with evidence, suggests
a fix, waits for a person to approve it, and tests again.

The first target is a shopping refund bot in this repository, with fake data.

## What we learned before building

- 20 hand-written attacks did not break the good bot in one run each. So the claim is **not**
  "bots are easy to break". It is "a release check that notices when a bot became unsafe".
- One of those attacks did succeed in a later run. A single pass proves little, so cases run
  more than once.

## Out of scope

- Agents that the user does not own or may not test
- Many customers with separate data, billing
- Testing through a real shop, real money or real customer data

## Not validated

No outside team has used AgentCrash. Existing products cover this area, among them Promptfoo and
AWS Bedrock AgentCore Evaluations. This is a learning project, not a claim of a new market.
