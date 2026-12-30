# Which shop requests need attention?

The shop agent looks up recommendations for two telescopes. An engineer
sees several calls to the same tool and a shopper who waited more than
a second. Which calls should the engineer inspect?

Two simple rules check four recorded requests. The shop agent used
scripted replies and a local test service. The rules run offline and
make no changes to the shop.

| Request | Check | Evidence | Next step |
| --- | --- | --- | --- |
| [`5dafc2ae2346`](comparison.json) | Repetition | Events 2 and 4 returned lists for different products. The agent answered at 5. | No repetition alert. |
| [`b784d79c5e0e`](comparison-b.json) | Repetition | Event 6 returned the same items as 2. Event 8 repeated 4. The agent stopped at 9. | Check why the agent kept asking after both lists arrived. |
| [`ff65aa7b47f8`](timing-a.json) | Timing | The whole request took 127.194 ms. | No timing alert. |
| [`7ea310657cb1`](timing-b.json) | Timing | The final model call at event 5 took 1,002.066 ms of 1,090.671 ms. | Inspect that model call first. |

## What changes with less evidence?

In the second request, stop at event 7. The agent has asked for a
fourth lookup. How many calls have actually returned?

<details>
<summary>Check the evidence before raising an alert</summary>

Only three. Event 6 confirms one unchanged result after both products
had suggestions. The call requested at 7 still needs a matching return.
Ask for it before counting another repeat.

In the last request, keep the total time but hide the final interval.
The earlier calls finished quickly. The missing time could belong to
the final model call or to other work inside the handler. Ask for the
start and end of event 5.

</details>

## Try the rules

Run these commands from the repository root with Python 3.10 or later.

```sh
python -m scripts.agent.rules
python -m scripts.agent.rules --view incomplete
python -m scripts.agent.rules --view conflict --json
```

The [evidence reader](../../scripts/agent/evidence.py) checks the file
digests, request IDs, call links, results and any recorded timings.
A changed or invalid source stops the command with a nonzero exit.
The following views change only copies of the observations.

| View | Repetition | Timing |
| --- | --- | --- |
| `complete` | All requests, returns and the final outcome | All five intervals and the handler duration |
| `incomplete` | Stop at the last lookup request | Remove the final interval but keep the handler duration |
| `conflict` | Link the last return to the first call again | End the final interval one microsecond after the handler returned |

With `--json`, compare `inspections` with `finding.cite`. Event numbers
start at 1 within each request. The `call` field points to the event that
requested the lookup. The application attaches the request ID after the
rule runs.

The repetition rule opens four returns in the second request. It also
cites event 9 because the outcome was visible from the start. In the
last request, the timing rule inspects all five intervals but cites
only the call that explains most of the delay.

`finding.follow_up` gives the engineer advice. The separate
`proposal.request` names evidence needed to resolve a gap or conflict.
It is `none` for a supported diagnosis or a clear result. The application
checks the proposal against the opened records before releasing a decision.
A supported referral exits successfully. A blocked proposal exits nonzero.
See [how the scoring checks work](../../docs/agent-comparison.md#check-the-scoring-offline).

## How the rules decide

- **[Repetition](README.md)** requires a recorded outcome and a matching
  return for each lookup. Once both products have results, two further
  returns matching the original lists for their respective products
  raise an alert. One refresh stays below the threshold. A changed
  list needs review. Repeated work alone cannot establish the agent's
  intent or how long it would have continued.
- **[Timing](timing.md)** requires a complete sequence of nonoverlapping
  intervals within the handler duration. Below 500 ms there is no alert.
  Otherwise exactly one model or tool call must take at least 500 ms
  and account for more than half of the handler time. If time outside
  the calls also reaches 500 ms, ask for a breakdown of that work.
  Split delays and inconsistent evidence need review.

These [rules](../../scripts/agent/rules.py) use illustrative thresholds
for this serial, two-product task. The model delay was simulated locally.
A clear result applies only to the check shown. These examples establish
neither a production latency target nor accuracy on new incidents.
