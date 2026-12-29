# Is the shop agent stuck?

A shopper wants to know which item appears in the suggestions for
**both** telescopes. Follow two recordings of this task and decide
when the on-call engineer has evidence of wasted work.

## Stop after the second tool request

The [first request](comparison.json) and [second request](comparison-b.json)
start the same way. Read each column of call IDs within its own request.

| Event | A · `5dafc2ae2346` | B · `b784d79c5e0e` | Observation |
| ---: | --- | --- | --- |
| 1 | `bc90fd99228d` | `ff9753ce0397` | Requested suggestions for Starsense Explorer |
| 2 | `bc90fd99228d` | `ff9753ce0397` | Received Lens Cleaning Kit and Red Flashlight |
| 3 | `98d8bcb4e9d4` | `719c022d820f` | Requested suggestions for Eclipsmart Travel |

**Each run shows two tool requests and one confirmed completion.**
The agent asked about a different telescope in event 3. Look for a
return with the same call ID and shop request. At this point the
evidence cannot distinguish a call still in progress from a failure
or a missing record.

<details>
<summary>Reveal events 4 and 5. Which request needs another look?</summary>

At event 4 in each run, the second call returned Lens Cleaning Kit and
Solar System Color Imager. The agent now has enough information to answer.

At event 5, **A** answered **Lens Cleaning Kit**, the only item on both
lists. **B** requested Starsense Explorer again under call `2afce546341e`.
The product changed from the previous call, but event 2 already covered
it. A refresh could turn up a different list. Check the return.

</details>

<details>
<summary>Reveal the last four events in B. Did the recommendation service fail?</summary>

| Event | Call | Observation |
| ---: | --- | --- |
| 6 | `2afce546341e` | Received the same two items as event 2 |
| 7 | `c8dc748887f1` | Requested Eclipsmart Travel again |
| 8 | `c8dc748887f1` | Received the same two items as event 4 |
| 9 | — | The shop agent's request handler raised error 500 without an answer |

**Investigate why the shop agent kept asking.** All four lookups
succeeded, which argues against a retry after a failed lookup. The
last two added nothing to the comparison. Check the agent's stopping
condition before escalating to the recommendation service.

The repeated tool name alone would also flag A. Checking only for
identical consecutive arguments would miss B. These events establish
repeated work on this task. They cannot tell us why the agent chose
each action or how long it would have continued.

</details>

## Inspect the evidence offline

With Python 3.10 or later, run these commands from the repository root.
Compare the two requests at event 5, inspect B just before the handler
outcome, then check both complete recordings.

```sh
python -m scripts.agent --both --through 5
python -m scripts.agent cases/agent/comparison-b.json --through 8
python -m scripts.agent --both
```

The [replay](../../scripts/agent/__init__.py) checks each request
separately. Every call needs a fresh ID and a matching successful
return before the next call. A product counts toward the comparison
only after its result arrives. An explicit cutoff shows only the
selected events. The cutoff must exist in each selected recording.
Without a cutoff, a missing outcome, unrelated return or inconsistent
answer stops the replay with a review message and a nonzero exit status.

For a different question, [compare two requests that both answered](timing.md).
Which part of the slower request kept the shopper waiting?

## What ran

These are development examples for the **shop agent**. The separate
[read-only investigator](../../docs/investigation.md) played no part.

- A local script supplies the model choices. In A it requests one lookup
  per telescope and computes the shared items from the returned lists.
  In B it keeps alternating between the same products. A loopback HTTP
  service supplies two fixed lists using
  [demo product IDs](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/postgresql/init.sql#L86-L91).
  No live model or recorded provider responses are involved.
- The [driver](../../scripts/agent/observe.py)
  calls the demo's [agent handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/agent/src/agents/agents.py#L59-L107)
  with empty history. It exposes only the built-in
  [recommendation tool](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/shared/tools.py#L168-L180).
  The agent runs that tool and the driver checks the actual HTTP lookups
  against the requested products in order. A completion requires a successful
  tool message with the matching call ID and expected items. The demo's
  [call counter](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/shared/tools.py#L27-L35)
  increments before the tool returns.
- Both runs allow eight [execution steps](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/agent/src/agents/agents.py#L101-L107).
  Each lookup takes one model step and one tool step. In B, the graph
  hit this limit and the handler raised an error. The driver recovered
  the last message history from an in-memory checkpoint. It records
  the handler status separately from the tool results. The status
  alone cannot identify the cause of an error in another request.
- Each run handles one request. The driver labels events from
  that conversation with a shortened ID from its first message. The
  sequence records message order only. It provides no latency measurement,
  model quality estimate or general loop detection rule.

## Record another comparison

Optional. Use Docker with a local Linux AMD64 engine. Pull the pinned
OpenTelemetry demo 3.2.0 agent image once, then choose an unused output
filename for each recording outside the repository.

```sh
docker pull ghcr.io/open-telemetry/demo:3.2.0-agent@sha256:b4624c4e4914455e1bd2ca7366469dcc9adfb594705cc888288e41f2fd0496b0
python -m scripts.agent.capture > ../shop-comparison.json
python -m scripts.agent ../shop-comparison.json
python -m scripts.agent.capture --repeat > ../shop-comparison-b.json
python -m scripts.agent ../shop-comparison-b.json
```

The [launcher](../../scripts/agent/capture.py) requires the cached image.
It disables external networking, publishes no ports and mounts no host
files. The agent and the temporary HTTP service run inside the same
container. Only the reduced, validated record goes to standard output.
Expect fresh request and call IDs on each run.
