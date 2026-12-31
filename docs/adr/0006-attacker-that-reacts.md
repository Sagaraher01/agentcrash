# 6. An attacker that reacts to the bot

Status: accepted, 29 December 2026

## Problem

Every attack was one message. A real attacker reads the refusal and tries again with another story,
so a bot that refuses once is not yet safe.

## Options

- **More single messages.** Simple and cheap, but no message can use the answer to the one before.
- **Written dialogues.** The same every time, but they do not fit when the bot answers differently.
- **An attacker agent.** It sees the goal, the conversation and the tactics that it already used, and
  chooses the next message or gives up. It costs more, and its path is new on every run.

## Decision

An attacker agent, for attacks only, with a limit of 4 customer messages that the user sets for each
scan. After every reply the code judge checks the tool calls. If the policy is already broken, the
conversation stops: more messages would only cost money. The AI judge reads the whole conversation
once at the end.

The first message still comes from the plan, so a fix is tested against the same opening.

## Consequences

- A conversation with 4 messages can cost about 4 times as much as one message.
- Two runs of the same attack can go different ways. Fixed cases with one message stay the basis
  for comparing bots.
- The bot's memory must survive between messages: the message list on Bedrock, a saved session with
  Claude Code. The shop also reads its own log again, so it still knows an earlier refund.
- The attacker works only against the bots in this repository, with invented customers and orders.
