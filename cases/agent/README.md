# Is the shop agent stuck?

A shopper wants to know which item appears in the suggestions for
**both** telescopes. The agent asks for recommendations twice. Should
the on-call engineer flag a loop?

## Stop after the second request

Follow the first three events in the [recording](comparison.json).
The call IDs link requests to their returns.

| Event | Call | Observation |
| ---: | --- | --- |
| 1 | `bc90fd99228d` | Requested suggestions for Starsense Explorer |
| 2 | `bc90fd99228d` | Received Lens Cleaning Kit and Red Flashlight |
| 3 | `98d8bcb4e9d4` | Requested suggestions for Eclipsmart Travel |

**Two requests, one confirmed completion.** The agent asked about a
different telescope in event 3. Look for a return with the same call ID
and shop request. At this point the evidence cannot distinguish a call
still in progress from a failure or a missing record.

<details>
<summary>Reveal the remaining events</summary>

4. Call `98d8bcb4e9d4` returned Lens Cleaning Kit and Solar System Color Imager.
5. The agent compared the two lists and answered **Lens Cleaning Kit**.

Both calls contributed to the requested comparison. The repeated tool
name alone would have produced a false alarm. Changing arguments alone
would also be weak evidence of progress. Here the two returns cover the
two requested products and the answer matches their intersection.

</details>

## Inspect the evidence offline

With Python 3.10 or later, run these commands from the repository root.
The first stops at event 3. The second checks the whole recording.

```sh
python -m scripts.agent --through 3
python -m scripts.agent
```

The [replay](../../scripts/agent/__init__.py) checks a single serial
comparison. It requires a distinct call ID for each product and a
matching successful result before the next request or final answer.
An explicit cutoff shows only the selected events. Without a cutoff,
a missing return, unrelated request or inconsistent answer stops the
replay with a review message and a nonzero exit status.

## What ran

This is a development control for the **shop agent**. The separate
[read-only investigator](../../docs/investigation.md) played no part.

- **Scripted inputs.** A local stand-in for the model requests one
  lookup per telescope and computes the shared items from the returned
  lists. A loopback HTTP service supplies two fixed lists using
  [demo product IDs](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/postgresql/init.sql#L86-L91).
  No live model or recommendation service supplied these choices.
- **Observed execution.** The [driver](../../scripts/agent/observe.py)
  calls the demo's [agent handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/agent/src/agents/agents.py#L59-L107)
  with empty history. It exposes only the built-in
  [recommendation tool](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/shared/tools.py#L168-L180).
  The agent runs that tool and the driver checks the actual HTTP lookups
  against the requested products. A completion requires a successful
  tool message with the matching call ID and expected items. The demo's
  [call counter](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/shared/tools.py#L27-L35)
  increments before the tool returns.
- **Scope.** Each run handles one request. The driver labels events from
  that conversation with a shortened ID from its first message. The
  sequence records message order only. It provides no latency measurement,
  model quality estimate or general loop detection rule.

## Record another comparison

Optional. Use Docker with a local Linux AMD64 engine. Pull the pinned
OpenTelemetry demo 3.2.0 agent image once, then choose an unused output
filename outside the repository.

```sh
docker pull ghcr.io/open-telemetry/demo:3.2.0-agent@sha256:b4624c4e4914455e1bd2ca7366469dcc9adfb594705cc888288e41f2fd0496b0
python -m scripts.agent.capture > ../shop-comparison.json
python -m scripts.agent ../shop-comparison.json
```

The [launcher](../../scripts/agent/capture.py) requires the cached image.
It disables external networking, publishes no ports and mounts no host
files. The agent and the temporary HTTP service run inside the same
container. Only the reduced, validated record goes to standard output.
Expect fresh request and call IDs on each run.
