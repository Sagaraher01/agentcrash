# Requirements

State on 2 January 2027. "Checked" names the proof, not an opinion.

## Functional

| ID | The system must | Checked by |
|---|---|---|
| F1 | plan tests from the written policy and write one customer message for each | tests, real scans |
| F2 | run every message against the chosen bot and record all tool calls | tests, real scans |
| F3 | decide with code whether a tool call broke the policy | tests |
| F4 | judge the reply with an AI model that must quote it word for word | tests, real scans |
| F5 | suggest an addition to the prompt after a failure, at most 3 times | tests, real scans |
| F6 | wait for a reviewer before a fix is tested, for as long as needed | tests, real scans |
| F7 | test again with the failed attacks and all normal requests | tests, real scans |
| F8 | show steps, evidence and scores on a web page | browser tests |
| F9 | keep a record of who started, approved or rejected | tests |
| F10 | compare changed bots with the good bot on fixed cases | tests, one real run |
| F11 | let a reviewer check the AI judge without seeing its verdict first | tests, browser test |
| F12 | show model calls, tokens and cost of each scan | tests, browser test |
| F13 | let the attacker react to the bot, up to 4 messages per attack | tests, real scan |
| F14 | show how long every step, test and model call of a scan took | tests, browser test |
| F15 | keep an attack that worked, or a written case, and run it again in later scans | tests, browser test, real scans |
| F16 | test a bot of our own by its address and its written rules | tests, browser test, real scan |
| F17 | block a pull request that changes the released bot without a passed crash test | tests, one pull request with a broken bot |
| F18 | let a person talk to a bot live, with a check after every reply | tests, browser test, real chats |

## Non-functional

| ID | Requirement | State |
|---|---|---|
| N1 | A worker crash repeats at most the step that was running | Checked by killing a worker during a scan |
| N2 | Two workers never run the same scan | Checked by a test |
| N3 | A case that could not run is an error, never a pass | Checked by tests |
| N4 | A member sees only their own scans; only a reviewer decides | Checked by tests |
| N5 | No secret in Git, the image or the logs | Design; no secret file is in Git |
| N6 | At most 2 active scans per user, 10 new attacks and 20 saved cases per scan, 3 tries per case | Checked by tests |
| N7 | AWS is created and removed with one command each | Template checked, **not deployed yet** |
| N8 | Fixed AWS cost of about 1.5 US dollars a day or less | Estimate, **not measured** |

No speed target is set yet: the time of a scan depends on the model, and Bedrock was not measured.
