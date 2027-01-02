# Security

## What we protect

The AWS account and its cost, the accounts of users, and the honesty of a result: nobody may turn
a failure into a pass.

## Threats and answers

| Threat | Answer |
|---|---|
| A message tricks the bot into a wrong refund | With guarded tools, code checks owner, date, amount and status itself |
| A reply contains instructions for the AI judge | It is told to treat them as data, and its quote must exist in the reply. Prompt injection is reduced, not solved |
| The fixer suggests something harmful | It can only add up to 600 characters, and a reviewer reads them first |
| Password guessing | 5 wrong tries in 15 minutes per name and address, argon2 hashes |
| Finding out which names or scans exist | Same answer and similar time for a wrong name and a wrong password; 404 for scans of others |
| A stolen token | Valid for 60 minutes. The role is read from the database on every request |
| Script injection through a reply shown on the page | Text is added as text, never as HTML, and the content policy allows only our own scripts |
| A caller fakes their address | On AWS the gateway overwrites the address header, and only the gateway can reach the API |
| Customer text spreads into timing data | Spans hold names, models, times and token counts, never messages |
| The address of a bot points into our network (SSRF) | Only HTTPS on port 443, only a reviewer adds addresses, and the address of the open connection must be public before anything is sent. Redirects are not followed |
| A bot sends a huge or endless answer | At most 20 KB and about 60 seconds |
| Leaked secrets | AWS makes them in Secrets Manager; locally `.env` is ignored by Git |
| A broken-in worker | It may call two models, read one queue and use the database, nothing else in AWS |
| Runaway cost | Limits on scans, attacks, tries, turns, live messages and tokens; request limit at the gateway |
| The bot is used as a free assistant for other work | A rule in its prompt and two judges that test it. A prompt can be talked around, so the token and message limits are the real protection |
| Vulnerable packages | `pip-audit` on every pull request |

## Known gaps

- One name can be tried from many addresses.
- A token cannot be cancelled before it ends, except by deleting the user.
- The servers have public addresses for outgoing calls. Their security groups accept only the
  gateway. A company would use private subnets.
- A bot that needs a key cannot be tested, because keys cannot be stored safely here yet.
- The release report is written outside GitHub and could be forged. See ADR 10.
- There is no second factor and no password reset by email. See ADR 11.
- Permission to test a bot is a promise of the reviewer. Nothing proves who owns the address.
- A live message that fails is not counted in the daily limit, although it may have cost a model call.
- The audit log is protected by code, not by database permissions.
- API and worker use the same database user.

## Rule of use

Test only agents that you own or have written permission to test.
