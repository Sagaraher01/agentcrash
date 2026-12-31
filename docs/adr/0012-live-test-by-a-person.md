# 12. A person can test a bot live

Status: accepted, 31 December 2026

## Problem

A scan is fast and wide, but a person could only read its results. Somebody who learns how a bot
fails, or shows it to others, wants to write a message, read the answer and react.

## Decision

A page "Live test". A user talks to a bot and sees each tool call and each broken rule. Code checks
every reply at once. The AI judge runs only on request, because it costs money. A reviewer can save the
chat as a test case. It does not replace the scan.

## How a message is answered

- **In the API.** Simple, but then the API needs the right to call models, and a request stays open.
- **Through SQS and the scan loop.** One path for all work, but a chat would wait behind a scan.
- **By a second process inside the worker (chosen).** The API writes the message to the table
  `live_chats`. The process looks there every second. It keeps the rights of the worker, needs no
  new AWS resource, and does not mix its model use with that of a scan.

A lost message is no problem here, because the user sees it and can write again. A scan is long and
must survive a crash, so it stays on SQS.

## Consequences

- The memory of a chat lives in the process. After a restart, open chats end with a clear message.
- One answer at a time. With several people at once, somebody waits a few seconds.
- With more than one worker, a new one would end the chats of the others. This needs a sign of life per
  worker first.
- Limits: 10 messages in a chat and 60 a day for each user, because every message costs money.
- A chat is private to the user who started it.
