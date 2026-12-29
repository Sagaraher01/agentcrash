# 3. The refund tool enforces the policy

Status: accepted, 28 December 2026

## Problem

A fix to a prompt can fail. In the first full run, a fix was approved and the bot still broke
the policy in 6 of 14 re-test cases. A prompt is an instruction, not a security control.

## Options

- **Better prompts only:** simple, but every answer can differ.
- **Check inside the tool:** code decides with the signed-in customer and the order data.
- **A second AI model that approves each call:** flexible, but slower, costs money and can be
  fooled as well.

## Decision

Check inside the tool. The unguarded tools stay available, because we need a bot that can fail
to test the tester.

## Consequences

- A fooled bot cannot pay a wrong refund, read another customer's order or see internal notes.
- The bot can still say something wrong, so the judges stay necessary.
- The guard and the code judge are written separately, so one mistake does not hide in both.
