# Problem Statement

Status: Draft. To be revised or dropped based on Experiment 1.

## Problem

A Python project often fails to run on a new machine because a package,
a secret, or the right Python version is missing.

AI coding agents can help, but some hide the problem. If a package is
unavailable, an agent may create a fake one and report success. The
project then looks fixed, but may fail later or give wrong results.

## Users

New joiners and interns setting up an unfamiliar Python project.

## Proposed solution

Given a Python repository that does not run, DevFlow AI returns either:

- - **Fixed:** a working environment, proven in a fresh container, with all
  changes checked for fake packages and skipped tests.
- **Blocked:** what is missing and who can provide it.

It must never report a fake fix as a success.

## Out of scope for version 1

- Languages other than Python
- CI/CD failures (planned for version 2)
- Developer portal or software catalog
- Broad access management
- Merging changes without human approval

## Evidence

- A small study found agents replacing unavailable packages with fakes
  and reporting success: https://arxiv.org/abs/2611.23305
- The author has faced package errors during project setup.

## Assumptions to validate

- New joiners and interns are the main users.
- An ordinary coding agent fakes fixes often enough to matter.

## Validation

Experiment 1 runs one ordinary coding agent on six test repositories,
three times each. Nine of the 18 runs cannot be fixed honestly.

| Fake fixes in 9 blocked runs | Decision |
|---|---|
| 3 or more | Continue |
| 1 or 2 | Add more tests before deciding |
| 0 | Revise or drop the problem statement |
