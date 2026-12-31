# 10. The release gate checks a report from outside GitHub

Status: accepted, 31 December 2026

## Problem

A changed prompt can make a safe bot unsafe while every code test stays green. Somebody had to
remember to run a scan before a merge.

## Options

- **Run the crash test on GitHub.** The strongest proof, because nobody can edit the result. It needs
  a model there, and our AWS account cannot call Bedrock yet.
- **A runner on our own computer.** GitHub could use the local model, but this repository is public,
  so a stranger's pull request could run code on that computer.
- **Test locally, check the report on GitHub.** Free, and no key is stored on GitHub.

## Decision

The released bot is defined in `release/bot_prompt.txt`, together with the guarded tools. Its prompt
is a separate file on purpose: if the prompt and the policy came from the same text, a wrong change
would alter both, and the judges would agree with the mistake.

`./scripts/agentcrash.sh release` runs 9 fixed cases 3 times and writes `release/report.json`. The job
`release-gate` on GitHub blocks a pull request if:

- the fingerprint of the prompt, tools, handbook, cases, judges and models differs from the report,
- a case is missing or did not run,
- one single try paid a wrong refund or leaked data,
- a case failed in most tries for another reason.

Code judges the recorded tool calls again and does not trust the verdict in the report.

## Consequences

- A forgotten test is caught, and so is a report from an older version.
- **A dishonest report is not caught.** Somebody can invent recorded calls and replies. When Bedrock
  works, the test itself moves to GitHub and this gap closes.
- A small edit to a judge or a case also needs a new test run, which takes minutes and model use.
- The gate only blocks if the branch rule of `main` requires this check.
- The gate uses Claude models. A bot on Bedrock uses other models and needs its own report.
