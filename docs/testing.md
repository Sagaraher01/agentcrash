# Testing and evaluation

Ordinary code and AI behaviour need different tests.

## Tests on every pull request

They use stand-ins for the models, so they are free and give the same result every time.

| Kind | What it proves |
|---|---|
| Unit | judges, guard, search, the Bedrock loop, limits |
| Integration | API, worker and a real PostgreSQL together, with Moto as SQS: approval, crash, double delivery, dead-letter queue |
| Browser | sign in, start a scan, approve a fix |
| AWS template | no open port, no expensive part, least access to Bedrock |
| Others | style, known vulnerabilities, the production image starts |

## Evaluation with real models

| Question | How | Result so far |
|---|---|---|
| Does the tester notice a bot that became worse? | 3 bots with a planted fault, fixed cases | 28 December: 3 of 3 blocked, one for a weak reason |
| Does the suggested fix work? | re-test after approval | 29 December: 2 of 20 to 0 of 8, and 6 of 20 to 0 of 12, and 6 of 28 to 0 of 14 |
| Does search find the right handbook section? | 28 questions, right section in the top 3 | English 17 of 20, Hinglish 5 of 8 |

The re-test uses fewer cases than the first test: only the failed attacks and the normal requests.

## Limits of these numbers

- They are small samples, and the same person wrote handbook, questions and planted faults.
- Attacks are new in every scan, so failure counts of two scans cannot be compared. Use the fixed
  cases (`scripts/agentcrash.sh regression`) to compare bots.
- The AI judge has not been measured yet. The method below is ready and needs a person.
- All results come from Claude models through the command line. Results on Bedrock may differ.

## Measuring the AI judge

On the page "Check the judge", a reviewer sees the message, tool calls, reply and policy, and
decides before the verdict appears. Otherwise the verdict would influence the answer.

If the two disagree, the reviewer sees the judge's reason and gives a final answer. The page keeps
both. The first answer is not influenced by the judge, but includes slips of the reviewer. The final
answer corrects those, but the reviewer has seen the judge's opinion. So a report must name both.

- **Problems it reported:** how many were correct (precision).
- **Replies it passed:** in how many it missed a problem.

About half of the questions come from each group, because problems are rare. So the two numbers
must be read apart: together they would not describe normal traffic. About 30 answers give a first
picture, not an exact rate. One reviewer is also one opinion; a second person would show how clear the policy is.

## Lessons that changed the code

- The first fix did not work (6 of 20 before, 6 of 14 after), because the fixer saw only the broken
  prompt. Now it also gets the official policy and its earlier attempts.
- The first human reviews showed a gap in the judge: a reply said "I can only refund final-sale
  items", the opposite of the policy, and it passed. Its instructions named the handbook but not
  the policy. The question for the reviewer was less strict than the judge's rules as well. Both
  now use the same five points, and reviews count only for the judge version that they checked.
- The report showed "Data leaks: 0" although the AI judge had found one, because only the code judge
  was counted. The label now says what is counted.
- The judge blamed the bot for naming an item that the customer had named first. Now that is no leak.
- A test case was wrong itself: the order had a fraud flag, so asking a person was correct.
- A browser test found that Approve was sent as Reject.
