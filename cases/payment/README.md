# Do both alerts belong to the payments team?

Two test orders failed. Each alert shows the same two fields from
checkout. The shop also recorded a successful order for comparison.
Each run used a fresh, isolated copy of the OpenTelemetry demo.

| Alert | Message prefix | Logged server address |
| --- | --- | --- |
| 1 | `failed to charge card` | `payment:50051` |
| 2 | `failed to charge card` | `payment:50051` |

<details>
<summary>Can you assign either alert yet?</summary>

Keep both open. Checkout logs the configured address even if the client
tries a different destination. The test client received gRPC status 13
(Internal) for both orders. Ask for the outgoing call and evidence
of receipt from the other end.

</details>

## Follow the calls

| Order | Checkout's outgoing `Charge` call | What payment recorded |
| --- | --- | --- |
| [Successful order](../healthy/checkout.json) | OK (0) | Received the test request and skipped the charge |
| [Alert 1](../routing/checkout.json) | Unavailable (14). Failed to resolve `badAddress` | No matching payment span in the recording |
| [Alert 2](checkout.json) | Unknown (2). The error text says `Invalid token` | Received the request and reported `Invalid token` |

<details>
<summary>Which team should investigate each alert?</summary>

**Alert 1 · Check routing.** The client selected `badAddress:50051`.
The [failed lookup](../routing/README.md) confirms the hostname. A missing
payment span alone could also mean a gap in telemetry.

**Alert 2 · Check payment handling.** Payment logged receipt of this call
and its handler reported an error. Ask why the handler returned that
message. The words `Invalid token` alone cannot establish that the shopper
provided a bad credential.

</details>

## Verify receipt for alert 2

Open the [recording](checkout.json). A trace groups work for one request.
Each span records one operation. Follow trace `630cf95a3fb2` from the test
client down to the handler. Each row names the previous operation as its
parent.

| Operation | Parent | Span | Observation |
| --- | --- | --- | --- |
| Checkout receives `PlaceOrder` | `a1500f706cce` | `1fb031043aa0` | Synthetic order returned Internal (13) |
| Checkout calls `Charge` | `1fb031043aa0` | `f962517884ff` | Client saw Unknown (2) and `Invalid token` |
| Payment receives `Charge` | `f962517884ff` | `bc5e22ffab2d` | Server reported `Invalid token` |
| Payment runs `charge` | `bc5e22ffab2d` | `e3ca79d65eed` | Synthetic handler recorded the exception |

The receipt and warning both name payment's server span. Two logging
paths exported copies of those events. The [observer](../../scripts/capture/observe.py)
checks that the times, span IDs and messages agree and keeps one pair.
Checkout's `rpc.client.duration` metric counted one failed call. Its
exemplar, a sample linked to the trace, identifies the outgoing client span.
The numeric status 2 comes from checkout. The payment server span contains
the error text without a numeric gRPC status.

## Replay offline

From the repository root with Python 3.10 or later, compare the alerts
first and then replay both failures against the healthy order.

```sh
python scripts/verify_incident.py --log-only
python scripts/verify_incident.py
```

To try a broken link, copy [checkout.json](checkout.json) to a new file
`../incomplete.json`. Set `payment_logs[0].span` to `f962517884ff`, the
client's span. Run `python scripts/verify_incident.py ../incomplete.json`.
The [checker](../../scripts/verify_incident.py) requests review and exits
with a nonzero status. The receipt must belong to the payment server.

## Reproduce all three outcomes

Optional. Follow [Run the local shop](../healthy/README.md#run-the-local-shop)
to obtain the pinned demo in `../otel-demo-3.2.0` and a fresh healthy
recording in `../checkout.json`. Use unused filenames for the failures.

```sh
python -m scripts.capture ../otel-demo-3.2.0 --routing-failure > ../routing.json
python -m scripts.capture ../otel-demo-3.2.0 --payment-failure > ../payment.json
python scripts/verify_incident.py ../routing.json ../payment.json --control ../checkout.json
```

The [launcher](../../scripts/capture/stack.py) enables one fault per
temporary shop. Each run uses the same [pinned images](../../scripts/capture/images.json)
and one synthetic order. Identifiers change between runs. The recording
excludes fault settings, raw messages, stack traces and payment details.

The OpenTelemetry Authors, [OpenTelemetry Demo 3.2.0](https://github.com/open-telemetry/opentelemetry-demo/tree/a099e92e31106ccd7466378655365bcafbfd5ccf)
([Apache 2.0](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/LICENSE)).
The [payment server](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/payment/index.js#L12-L32)
logs receipt and propagates the error. The [handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/payment/charge.js#L45-L66)
can raise the simulated error before it reaches the
[synthetic charge check](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/payment/charge.js#L106-L122).
The failed span therefore has no `charged` field. Only the
[successful order](../healthy/README.md) records `charged=false`.
