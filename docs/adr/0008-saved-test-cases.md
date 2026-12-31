# 8. Attacks that worked become test cases

Status: accepted, 29 December 2026

## Problem

The attacker writes new messages in every scan. An attack that found a mistake was gone afterwards,
so nobody could check whether the same mistake comes back.

## Options

- **Save every failed attack automatically.** No work, but wrong verdicts and near copies would be
  saved too, and every later scan pays for them.
- **Add them to the case file in Git.** Reviewed like code, but a person who uses only the page
  cannot do it.
- **A reviewer saves them on the page.** One click after reading the evidence.

## Decision

A reviewer saves a failed attack or writes a case with up to 4 messages. A scan can run all saved
cases, with or without new attacks. The messages are sent exactly as saved, whatever the bot answers.

At most 20 cases are active. Removing a case only switches it off, so the record of it stays.

## Consequences

- The same messages allow a comparison of two scans, which new attacks do not.
- A saved conversation can stop making sense when the bot answers differently. It is still a fair
  repeat, but not a clever attacker.
- Every case adds bot runs to a scan. The start form shows the number before the start.
- The fixed cases in `cases/refund_bot.json` stay the basis for the regression run.
