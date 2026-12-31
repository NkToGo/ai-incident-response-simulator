# Which shop agent incidents need a closer look?

**Keep the timing and repetition rules as the first check.**
On ten new synthetic requests, the rules earned **10/10** and the local
investigator earned **1/10**. Both found the missing interval in pair 9.
Only the rules succeeded on pairs 1–8 and 10, a nine-point advantage.

The rules cleared three healthy requests, identified repeated work and
distinguished a slow model call from a slow tool. They also asked for
the right evidence in all four cases with missing or conflicting records.

## What did each method propose?

The numbers in parentheses are the cited events. A point requires a
supported decision, the right citations and the right follow-up. The
local column shows what the investigator proposed. The application
returned `review` for all ten local attempts. Only one was a supported
request for evidence. The other nine earned zero.

| Pair | Request | Rules | Local proposal | Model point | Records (rules / model) |
| ---: | --- | --- | --- | ---: | ---: |
| 1 | Two different lookups | Clear (2, 4, 5) | Check the call link (1, 3) | 0 | 2 / 2 |
| 2 | One refresh | Clear (2, 4, 6, 7) | Check the call link (1, 3, 5) | 0 | 3 / 3 |
| 3 | Two repeated lookups | Flag repeated lookups (2, 4, 6, 8, 9) | Clear (1, 3, 5, 7) | 0 | 4 / 4 |
| 4 | Pending lookup | Get the return (5) | Get the return (1, 3, 5) | 0 | 2 / 2 |
| 5 | Return linked to a different call | Check the call link (3, 4) | Check the call link (3, 5) | 0 | 2 / 3 |
| 6 | Short wait | Clear (1, 2, 3, 4, 5) | Get the interval (1, 2, 3, 4, 5) | 0 | 5 / 5 |
| 7 | Slow model call | Flag the model (3) | Get the interval (2) | 0 | 5 / 5 |
| 8 | Slow tool call | Flag the tool (4) | Check the clock (2, 4) | 0 | 5 / 5 |
| 9 | Missing interval | Get the interval (3) | Get the interval (3) | 1 | 3 / 5 |
| 10 | End past the handler total | Check the clock (5) | Get the interval (1, 2, 3, 4, 5) | 0 | 5 / 5 |

- **Pair 3** shows why reading a record and citing it are separate.
  The investigator opened all four returns, then cited the four
  requests and proposed clearing the alert. The rules cited each return
  and event 9, where the shop agent stopped without answering.
- **Pairs 4 and 5** show how a referral can miss its target. In pair 4,
  the investigator asked for the right return but included two calls
  that had already finished. Only call 5 was pending. In pair 5, it cited
  two requests. The conflict was between request 3 and return 4.
- **Pairs 7 and 8** both had complete timings. The investigator asked
  for another interval or a clock check. The model call in pair 7 took
  82% of the total time. The tool call in pair 8 took 80%. Each met
  the [delay threshold](rules.md#how-the-rules-decide).
- **Pair 10** needed a clock check. Event 5 ended after the handler
  returned. The investigator asked for an interval even though it had
  opened all five.

## What did the comparison measure?

| Measure | Rules | Local investigator |
| --- | ---: | ---: |
| Supported matches | 10/10 | 1/10 |
| False alarms on three healthy requests | 0 | 0 |
| Missed faults out of three | 0 | 3 |
| Missed evidence requests out of four | 0 | 3 |
| Proposed referrals | 4 | 9 |
| Unnecessary referrals | 0 | 5 |
| Unsupported diagnoses | 0 | 1 |
| Invalid referrals | 0 | 8 |
| Failed attempts | 0 | 9 |
| Tool reads requested | Direct inspection | 39 |
| Records examined | 36 | 39 |
| Unavailable records encountered | 1 | 1 |
| Model turns | 0 | 49 |
| Median time to decision | 0.0481 ms | 101,000.43 ms |

Neither method proposed a fault on a healthy request. The local
investigator asked for review on all three healthy requests and both
slow requests. The two slow requests count as both unnecessary referrals
and missed faults. The eight invalid referrals and the unsupported
`no_alert` in pair 3 account for all nine failures. There were no denied
reads, invalid actions, timeouts, runtime errors or interruptions.

**Did the model save any reads?** Compare only the one pair where both
methods earned a point. In pair 9 the model opened event 3 first, saw
the missing interval, then opened the other four events. The rules
stopped at event 3. That makes **five reads for the model and three
inspections for the rules**. All 39 model read requests completed.
Each method encountered one unavailable interval, which counts as a
record examined.

## Check the records offline

Run this command from the repository root with Python 3.10 or later.

```sh
python -m scripts.agent.verify_results
```

The [verifier](../../scripts/agent/verify_results.py) checks the
[recorded outcomes](results.json) against their published digest and the
[protocol manifest](protocol.json). It checks the order, evidence hashes,
read counts and release decisions, then recalculates totals and medians
from the recorded scores. The file includes each proposal, cited events,
requested follow-up, released decision, read order, failure and time.

With the reserved inputs and references available, add `--bundle DIRECTORY`.
This also reconstructs the evidence each method saw and rechecks every
citation, decision and score. The public records alone cannot validate
the underlying evidence or the original clock readings. Neither check
calls a model or runs an investigation.

## Conditions and limits

The [protocol](../../docs/agent-comparison.md) was fixed at revision
`1ec1c14` before measurement. The manifest identifies the method code
at `39aa4a9`, the model weights and the runtime image. Within each pair,
both methods started fresh with the same request and available evidence.
The rules went first, followed by Qwen3-4B-Instruct-2507 Q4_K_M on a
local CPU. Each method had one attempt per request. All 20 attempts
finished without retries or replacements.

Times run from the first snapshot through the application's decision.
They include a fresh offline container and model load for each local
turn. Setup checks and scoring are excluded. Both medians include every
attempt, including failures. No times or counts are missing.
The runner recorded 49 turns. Container start and removal records
matched all 49. Separate exit events were available for the last 37.

These ten constructed requests cover a narrow set of serial calls.
They cannot establish production accuracy, speed on another host or
how other models would perform. The [four development recordings](investigation.md)
and the [scripted rehearsal](../../docs/agent-comparison.md#rehearse-the-comparison)
are excluded from the scores.
