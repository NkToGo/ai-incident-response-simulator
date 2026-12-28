# Why did checkout fail?

Each simulated order has one failed attempt. All three checkout logs show
the same two fields.

| Message prefix | Logged server address |
| --- | --- |
| `failed to charge card` | `payment:50051` |

Is that enough to send every incident to the payments team?

<details>
<summary>Check what the log establishes</summary>

Checkout reported a failed charge. The address field comes from its
configuration. It cannot tell you on its own which destination the client
tried or whether the payment service received a request. The full error
text can contain more detail. Only the two fields above are shown here.

</details>

## Follow each attempt

The connection record shows the destination the client tried. Match each
payment record to the same attempt before using it. Which order needs a
routing check, which needs a payment check, and which needs more evidence?

| Order | Connection record | Payment record |
| --- | --- | --- |
| A | Lookup failed for `badAddress:50051` | None available |
| B | Connected to `payment:50051` | Invalid token |
| C | None available | None available |

<details>
<summary>Reveal the three findings</summary>

**A · Check routing.** The client tried a different address from the one
in the log. Check why checkout selected that destination before changing
anything in the payment service.

**B · Check payment handling.** The service received this attempt and
reported an invalid token. That establishes where to look next. It does
not explain why the token failed.

**C · Get the connection trace.** A missing payment record could mean
the request never arrived or that the record is missing. Keep the
investigation open.

</details>

Compare order A with a [recorded lookup failure](../routing/README.md)
and order B with a [recorded payment error](../payment/README.md).
Then follow a [successful checkout](../healthy/README.md) to the payment handler.

## Run one order

From the repository root, compare the two views of order A.

```sh
python scripts/verify_case.py --order A --log-only
python scripts/verify_case.py --order A
```

Try `B` or `C` in place of `A`. The [checker](../../scripts/verify_case.py)
uses the configured address and the available records. It never uses an
order letter or a fault switch to select the finding. A conflicting
payment record or mismatched attempt ID calls for review.

## Source

The OpenTelemetry Authors, [OpenTelemetry Demo 3.2.0](https://github.com/open-telemetry/opentelemetry-demo/tree/a099e92e31106ccd7466378655365bcafbfd5ccf)
([Apache 2.0](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/LICENSE)).

- The [default settings](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/.env#L119-L120)
  give the payment address. The [checkout error log](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/checkout/main.go#L259-L272)
  uses that configured value.
- The [checkout client](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/checkout/main.go#L503-L519)
  can switch to a different address. The [payment handler](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/payment/charge.js#L56-L67)
  can return a simulated token error.
- Both [fault switches](https://github.com/open-telemetry/opentelemetry-demo/blob/a099e92e31106ccd7466378655365bcafbfd5ccf/src/flagd/demo.flagd.json#L156-L178)
  start off. The [source facts](source.json) record the relevant values.
  The [orders and observations](orders.json) are constructed examples.
  Attempt IDs, lookup outcomes and missing records are simulated. No live
  traces were collected.

### Verify the source facts

Optional. Keep an unmodified copy of the demo outside this repository.
The clone requires network access. The verifier itself works offline.
Use an unused destination for the clone.

```sh
git clone --depth 1 --branch 3.2.0 https://github.com/open-telemetry/opentelemetry-demo.git ../otel-demo-3.2.0
python scripts/verify_source.py ../otel-demo-3.2.0
```

The [verifier](../../scripts/verify_source.py) converts CRLF line endings
to LF and checks the SHA-256 digests of four files before rebuilding the
facts in memory. It reads the settings as text and runs no upstream code.
