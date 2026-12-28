# Did payment receive this order?

Yes. The [recording](checkout.json) follows one synthetic order for a
telescope through the OpenTelemetry demo. The shop returned an order
with the requested item. Payment processed the test request and skipped
the charge. Compare this order with a [recorded lookup failure](../routing/README.md)
or the [three simulated failures](../checkout/README.md).

## Follow the call

A trace groups work for a request. Each span records one operation.
Start at the client span ID in `receipt.span`. Read down the table, checking
that each operation names the preceding span as its parent. All four
spans have the same trace ID as the request. A gRPC status of zero
means the call succeeded.

| Service and operation | Parent | Span | What it establishes |
| --- | --- | --- | --- |
| Checkout receives `PlaceOrder` | `ac5f6c61092d` | `ef5963bf5ebd` | Checkout returned one item and an order ID. |
| Checkout calls `Charge` | `ef5963bf5ebd` | `7242fa466af4` | The outgoing payment call succeeded. |
| Payment receives `Charge` | `7242fa466af4` | `6782efb27236` | Payment handled that same call. |
| Payment runs `charge` | `6782efb27236` | `d6df05da1b4c` | Payment recognized a test and recorded `charged=false`. |

The order placement log points back to the first span. Its order ID matches
the response. The payment counter recorded one transaction across the
service. It has no request ID, so it cannot establish that link on its own.

## Replay offline

From the repository root with Python 3.10 or later, run

```sh
python scripts/verify_baseline.py
```

To try a broken link, copy [checkout.json](checkout.json) to
`../incomplete.json`, change the payment server's `parent` to
`ac5f6c61092d` and run `python scripts/verify_baseline.py ../incomplete.json`.
The [checker](../../scripts/verify_baseline.py) requests review and exits
with a nonzero status even though every call still says it succeeded.

## Run the local shop

Optional. Use a local Docker engine for Linux on x86-64 with Docker Compose,
Git and Python. Image downloads and the source clone need network access.
Use unused paths for the source and output. Run from the repository root.

```sh
git clone --depth 1 --branch 3.2.0 https://github.com/open-telemetry/opentelemetry-demo.git ../otel-demo-3.2.0
python -m scripts.capture ../otel-demo-3.2.0 > ../checkout.json
python scripts/verify_baseline.py ../checkout.json
```

The [launcher](../../scripts/capture/stack.py) checks four source files
against pinned digests and creates a uniquely named Compose project.
It starts 12 services on an internal network with no published ports.
The collector mounts only its read-only configuration file and an
in-memory volume. Checkout and the product catalog each have a 64 MiB
limit to accommodate their health probes. The load generator and AI
services stay off.

The [client](../../scripts/capture/request.js) runs inside that network.
It uses the payment image's gRPC libraries to add one item and call
`PlaceOrder` once with `synthetic_request=true`. The client checks the
returned item. The launcher waits for telemetry, prints a resource sample
to standard error, checks service exit codes and removes the project and
volumes. A forced kill fails the capture. Downloaded images remain cached.
Only a verified recording goes to standard output.

## Source and limits

The OpenTelemetry Authors, [OpenTelemetry Demo 3.2.0](https://github.com/open-telemetry/opentelemetry-demo/tree/a099e92e31106ccd7466378655365bcafbfd5ccf)
([Apache 2.0](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/LICENSE)).
The [image list](../../scripts/capture/images.json) pins every version and
digest. The [checkout handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/checkout/main.go#L192-L348)
places the order. The [payment handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/payment/charge.js#L106-L122)
counts completed test transactions even when it skips the charge.

The [collector](../../scripts/capture/collector.yaml) writes traces, logs
and metrics to memory. The [capture code](../../scripts/capture/observe.py)
selects the four spans, one log event and one cumulative counter. It replaces
identifiers with fresh aliases and drops payloads, addresses, free text and
flag evaluations. Compare relationships across runs. IDs will differ.

The recorded run used Docker Engine 29.8.2 and Compose 5.6.0 with Linux
containers on Windows. The 12 services used about 348 MiB in one sample
after checkout. This excludes Docker overhead and the short-lived client.
It is a single observation, unsuitable for sizing a deployment. The check
covers the checkout and payment path only. It does not test the storefront
or establish the cause of any failed order.
