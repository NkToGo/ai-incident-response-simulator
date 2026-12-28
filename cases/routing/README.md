# Should the payments team take this incident?

A shopper tries to buy a telescope. Checkout fails. The first alert
shows two fields from the checkout log.

| Message prefix | Server address |
| --- | --- |
| `failed to charge card` | `payment:50051` |

Did checkout reach the payment service?

<details>
<summary>What can you tell from the alert?</summary>

Keep the incident open. Checkout fills in the address from its configuration.
The alert omits the rest of the error message. Ask for the destination
the client selected and the outcome of that call.

</details>

## Compare the two orders

The same test client ordered one telescope in two separate runs of the
isolated shop. The table follows each order within its own trace.

| Observation | [Successful order](../healthy/checkout.json) | [Failed order](checkout.json) |
| --- | --- | --- |
| Response to the shopper | Order returned with one item | Checkout returned an internal error |
| Checkout's outgoing payment call | Succeeded | Failed while looking up `badAddress` |
| Evidence at payment | Payment handled the test and skipped the charge | No matching payment span in the recording |

<details>
<summary>Which team should investigate first?</summary>

**Start with checkout routing.** The gRPC client selected
`badAddress:50051`. The outgoing call failed to resolve that hostname
to an IP address. Check why checkout selected a destination that differs
from `payment:50051` before changing anything in payment.

The failed lookup is the positive evidence. A missing payment span alone
could also mean a gap in telemetry. These records do not explain why
checkout selected the other address.

</details>

## Check the links between records

All records for the failed attempt share trace `dc79fa6ae9e8`. A span
identifies one operation within that trace.

1. The test client supplied parent `70a680e1e1e7`. Checkout's `PlaceOrder`
   span `a412720bc75e` names that parent. Both the span and the client
   report gRPC status 13 (Internal).
2. The failure log and the gRPC client's original dial target both refer
   to `a412720bc75e`. The client also created a payment channel at startup.
   That entry has no request ID and cannot establish the target of this call.
3. Checkout's outgoing `Charge` span `0d08e9ffa7a7` names `a412720bc75e`
   as its parent. It reports status 14 (Unavailable) and the failed DNS
   lookup. The hostname matches the dial target. The port comes from the
   dial record.
4. Checkout recorded one failed `Charge` call in its `rpc.client.duration`
   metric. Its exemplar, a sample linked to a trace, points to
   `0d08e9ffa7a7`. Repeated exports of this cumulative count still describe
   one call.

## Replay offline

Run these commands from the repository root with Python 3.10 or later.

```sh
python scripts/verify_incident.py cases/routing/checkout.json --log-only
python scripts/verify_incident.py cases/routing/checkout.json
```

The first view requests review. The second checks the
[healthy control](../healthy/README.md) and the failed attempt separately.
To test a missing record, copy [checkout.json](checkout.json) to
`../incomplete.json`, set `dial` to `null` and run
`python scripts/verify_incident.py ../incomplete.json`. The
[checker](../../scripts/verify_incident.py) exits with a nonzero status
and requests the missing target.

Omit the filename to compare both failures. The
[other failed order](../payment/README.md) reached the payment handler.

## Reproduce the failure

Optional. Follow [Run the local shop](../healthy/README.md#run-the-local-shop)
to obtain the pinned source and a fresh healthy recording in
`../checkout.json`. Use a new path for the failed recording.

```sh
python -m scripts.capture ../otel-demo-3.2.0 --routing-failure > ../failed.json
python scripts/verify_incident.py ../failed.json --control ../checkout.json
```

The [launcher](../../scripts/capture/stack.py) enables the demo's routing
fault in a temporary copy. It uses the same [images](../../scripts/capture/images.json)
and [synthetic client](../../scripts/capture/request.js) for both orders.
The [observer](../../scripts/capture/observe.py) reads checkout's gRPC
diagnostics and the collector's traces, logs and metrics. It retains
the two demo destinations and replaces request identifiers with aliases.
Raw messages, resolver IP addresses, flag evaluations and the fault setting
stay out of the replay.

Source code from the OpenTelemetry Authors,
[OpenTelemetry Demo 3.2.0](https://github.com/open-telemetry/opentelemetry-demo/tree/a099e92e31106ccd7466378655365bcafbfd5ccf)
([Apache 2.0](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/LICENSE)).
The [checkout error handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/checkout/main.go#L259-L272)
logs the configured address. The [payment client](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/checkout/main.go#L503-L519)
selects the destination separately.
