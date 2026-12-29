# Where did the shopper wait?

Two shoppers ask which accessory appears in the suggestions for both
telescopes. Both get the right answer. One waits almost a second longer.
Should the on-call engineer investigate the recommendation tool, the
model call or the rest of the shop agent?

| Shop request | Time inside the handler |
| --- | ---: |
| [`ff65aa7b47f8`](timing-a.json) | 127.194 ms |
| [`7ea310657cb1`](timing-b.json) | 1,090.671 ms |

The second request took **963.477 ms longer**. The totals alone cannot
tell us which part of the request took more time.

<details>
<summary>Check the two lookups in each request</summary>

| Event | First request | Second request |
| --- | ---: | ---: |
| 1. Model requests Starsense Explorer suggestions | 0.972 ms | 0.588 ms |
| 2. Tool returns the first list | 17.468 ms | 13.476 ms |
| 3. Model requests Eclipsmart Travel suggestions | 0.205 ms | 0.198 ms |
| 4. Tool returns the second list | 6.480 ms | 6.213 ms |

In the longer request, events 1 and 2 share call ID `6aa523743fe5`.
Events 3 and 4 share `b32c070342fa`. Both calls completed successfully.
Together the tool calls took 19.689 ms, **4.259 ms less** than in the
first request. The final model call and time outside the calls are
still unaccounted for.

</details>

<details>
<summary>Check the answer and account for the full request</summary>

At **event 5**, the model answered **Lens Cleaning Kit** in both runs.
That call took 0.241 ms in the first request and 1,002.066 ms in the
second. **Investigate the final model call first.** Both recommendation
lookups had already returned.

| Inside the handler | First request | Second request | Change |
| --- | ---: | ---: | ---: |
| Three model calls | 1.418 ms | 1,002.852 ms | +1,001.434 ms |
| Two tool calls | 23.948 ms | 19.689 ms | −4.259 ms |
| Other handler time | 101.828 ms | 68.130 ms | −33.698 ms |
| **Total** | **127.194 ms** | **1,090.671 ms** | **+963.477 ms** |

The final call grew by more than the total did because the earlier
calls and the rest of the handler took less time. The remaining
handler time includes setup and gaps between calls. These records
cannot break it down further.

</details>

## Inspect the recordings offline

Run with Python 3.10 or later from the repository root. Start with the
totals or stop at any event from 1 through 5. The full view checks the
matching returns, product lists, answer and timing of both requests.

```sh
python -m scripts.agent.timing --totals-only
python -m scripts.agent.timing --through 4
python -m scripts.agent.timing
```

The [replay](../../scripts/agent/timing.py) subtracts the first request's
times from the second's. It compares individual calls and the remaining
handler time to show the largest increase in the longer request. Tied
increases, missing intervals and conflicting measurements need further
review. The examples cover serial calls only.

## What was measured

The [driver](../../scripts/agent/observe.py) runs the pinned shop agent
with a local recommendation service. It uses the demo's
[asynchronous model wrapper](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/agent/src/agents/llm.py#L54-L62)
with scripted replies. In the second run it asks that wrapper to pause
for one second on the final turn. The read-only investigator takes no
part. These are local simulations. No provider latency was measured.

A monotonic clock measures the [request handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/agent/src/agents/agents.py#L59-L60)
from invocation to return. It excludes container startup and recording
export. Each model or tool callback pairs with its finish by run ID.
The resulting message ID links the interval to one event. The recording
stores start and end offsets in microseconds from the handler start.
Each request has its own clock origin.

To capture another pair, follow the [local Docker setup](README.md#record-another-comparison)
and choose unused output paths. The exact timings will vary.

```sh
python -m scripts.agent.capture --timing ordinary > ../first.json
python -m scripts.agent.capture --timing delayed > ../second.json
python -m scripts.agent.timing ../first.json ../second.json
```
