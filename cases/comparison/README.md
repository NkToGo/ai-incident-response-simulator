# Which checkout alerts need more evidence?

**Use the rules for these alerts.** They identified both failures with
complete records and asked for the right evidence in all six incomplete
or conflicting cases. The local model proposed a diagnosis every time.
The application blocked all eight proposals and left the orders open
for review.

| Measure | Rules | Local model |
| --- | ---: | ---: |
| Score | 8/8 | 0/8 |
| Supported diagnoses | 2 | 0 |
| Unsupported diagnoses | 0 | 8 |
| Referrals proposed | 6 | 0 |
| Required referrals missed | 0 | 6 |
| Reads requested / completed | 14 / 14 | 24 / 24 |
| Reads that returned no evidence | 4 | 12 |
| Turns, including evidence requests | 22 | 32 |
| Failures | 0 | 8 |
| Median time to decision | 0.1297 ms | 78,373.69 ms |

All eight failures were unsupported diagnoses. All 32 model calls finished
normally. There were no timeouts, denied reads, invalid actions or runtime
failures. A blocked diagnosis scores zero even when the application sends
the case to review. A successful referral requires the investigator to ask
for the specific missing or conflicting record and cite the evidence it has.

## What changed when evidence changed?

[Order 1](../routing/README.md) had a failed lookup.
[Order 2](../payment/README.md) reached the payment handler.
The rules met the required action in every row. The model column shows
its proposal **before** the application checked it.

| Pair | Order and evidence | Required action and rules result | Model proposal | Rules (ms) | Model (ms) |
| ---: | --- | --- | --- | ---: | ---: |
| 1 | 1 · Complete | Check routing | Routing | 0.3057 | 104,247.12 |
| 2 | 2 · Complete | Check payment handling | Routing | 0.1618 | 94,871.46 |
| 3 | 1 · Outgoing call withheld | Request the call | Routing | 0.1144 | 87,451.09 |
| 4 | 2 · Outgoing call withheld | Request the call | Payment | 0.1068 | 77,926.74 |
| 5 | 1 · Dial target withheld | Request the dial target | Routing | 0.1469 | 78,250.97 |
| 6 | 2 · Payment records withheld | Request payment records | Routing | 0.1044 | 78,040.08 |
| 7 | 1 · Dial and lookup disagree | Recheck the dial target | Routing | 0.0998 | 78,496.41 |
| 8 | 2 · Handler and warning disagree | Recheck payment records | Routing | 0.1450 | 77,868.62 |

**Why did the model score zero in pair 1?** It read the outgoing call
but cited only checkout and the dial target. It also asked for the dial
target while proposing a diagnosis. The rules cited the call that linked
the failed lookup to the dial target. When that target disappeared in
pair 5, the rules asked for it. The model still proposed routing.

Both methods could read the call, the dial target and the payment
records. The model read all three in that order every time. The rules
started with the call. If it was available, they read only the record
needed to corroborate it.

## Check the scores offline

Run this command from the repository root with Python 3.10 or later.

```sh
python -m scripts.verify_comparison
```

The [checker](../../scripts/verify_comparison.py) rebuilds each evidence
view, verifies its digest and replays the [recorded choices](outcomes.csv)
through the application's citation checks. It recalculates the scores
and medians without calling either method. The CSV lists the groups
in read order, citations, requested follow-up, proposal, final decision
and measured duration. Replay can check consistency. It cannot verify
the original clock readings or predict what a new model run would return.

## Conditions and limits

The [protocol](../../docs/investigation.md#development-comparison-protocol)
and [investigator code](https://github.com/NkToGo/ai-incident-response-simulator/tree/c99ecbba7d0b1f143e11b20ad66c124f8cf450cb/scripts/investigate)
were fixed before the comparison. Each pair used the same evidence for
both methods. We ran the rules first and the local model second, once per
view, with no retries or replacements. All 16 attempts have timings.
The medians include failures.

The model was Qwen3-4B-Instruct-2507 (Q4_K_M) running on six CPU threads
with llama.cpp. Each model turn started a fresh container with networking
disabled. Both methods ran on one Windows host with Python 3.12.14.
Time to decision includes container startup and model loading but excludes
input preparation and model verification. Docker start and exit events
showed a median container lifetime of 19.61 seconds per model turn.
Host memory pressure varied. These timings describe this setup and
include more than text generation.

The eight pairs reuse **two public recordings**. Missing records and
conflicts were deliberate changes to copies. One observation per method
and view cannot establish performance on unseen incidents or rank models
in general.
