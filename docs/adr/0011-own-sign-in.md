# 11. Own sign-in now, Amazon Cognito later

Status: accepted, 31 December 2026

## Problem

A few known people use AgentCrash. They need a password, a role, and a way to lose access at once.

## Options

- **Our own sign-in (present).** Argon2 hashes, 60-minute tokens, a limit on wrong tries, and the role
  read from the database on every request. It works without AWS, on a laptop and in tests.
- **Amazon Cognito.** AWS stores the passwords and adds password reset by email, a second factor and
  sign-in with a company account. The first 10,000 monthly users that sign in directly are free. The
  application still needs its own table for roles and ownership.

## Decision

Keep our own sign-in. An administrator creates every account, so there is no registration and no
password reset by email that Cognito would replace.

## When to change

Any one of these is enough: outside users who register themselves, a required second factor, or
sign-in with a company account. The change stays in `server/security.py`: the API would verify
Cognito's signed token instead of ours and keep reading the role from our database.

## Consequences

- We are responsible for the password code, and it has no second factor.
- A forgotten password needs an administrator.
