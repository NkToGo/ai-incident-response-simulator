# Investigate a recorded checkout

Run `python -m scripts.replay` from the repository root with Python 3.10
or later. Open `dist/checkout.html` locally. You can move the finished
file to another computer. Rebuild it after changing the source or recordings.

## Read the map

The test client calls checkout. Checkout tries to call payment. Choose a
service or connection to inspect its record. The highlighted service owns
the selected observation. A dashed link marks missing evidence. A cross
marks the observed lookup failure. A missing payment span by itself cannot
tell you whether payment received a request.

**Alert only** shows just the message prefix and configured address.
Both alerts call for review in this view. The complete records stay in
the offline file. The switch changes what you see and provides no access
control. The healthy order has no failure alert.

## Check a finding

- The [lookup failure](../cases/routing/README.md) has a client dial
  target and a failed DNS lookup for the same host. Compare that target
  with the address in the checkout log.
- The [payment error](../cases/payment/README.md) has a matching server
  span, receipt, handler exception and warning. These show where the
  error surfaced. Its message alone cannot establish why it happened.
- The [healthy order](../cases/healthy/README.md) has a completed response
  and an explicit `charged=false` on the test handler.

The timeline follows the call chain, then the return to the client.
The numbers show sequence only. The recordings contain no timestamps
or measured durations. The supporting metric sits outside the sequence.
For a failed order, its exemplar identifies the outgoing call. The
healthy counter covers the whole run and has no request ID.

## Compare changes for a failed lookup

Choose **Alert 1**, **Full evidence**, then **Compare changes**.
Match the trace and outgoing `Charge` span in the dialog to the failed
lookup in the inspector. The dial record shows `badAddress:50051`.
The checkout log lists the configured destination, `payment:50051`.
Only the full lookup failure has the evidence for this exercise.

| Simulated change | Effect on the next call |
| --- | --- |
| Restore the route | Checkout uses `payment:50051`. This addresses the mismatch. Payment could still fail. |
| Restart payment | The restart count increases by one. Checkout still tries `badAddress:50051`. |

Select either option to preview its effect. Use **Leave open** or Escape
to discard the choice. **Approve & apply** applies the displayed change
once in this tab. The restart count starts at zero in the simulation.
The incident stays open. Choose **View change** to return after closing
the dialog.

## Verify recovery

Choose **Run recovery check**. The browser sends a new one-item test
order through the simulated checkout. In this model, only the configured
payment address resolves. The payment handler records each call it
receives and returns success without charging. Everything runs in memory.
There is no network request, retry of the original order or real payment.

Compare **Before · Recorded** with **After · Simulated**. Expand
**Inspect the simulated request and records** to check the IDs and
gRPC status codes. The [verifier](../scripts/replay/verification.js)
requires all three observations for the new request.

- Checkout returns a one-item order on the new trace.
- The outgoing `Charge` call succeeds at the approved destination.
- Exactly one successful payment record shares the new trace and names
  that call's span as its parent. It must say `synthetic=test` and
  `charged=false`.

| Try this | What the check shows | Incident |
| --- | --- | --- |
| Restore the route | The order returns and the payment record matches. | Recovery verified in simulation |
| Restart payment | Lookup fails again (14), checkout returns an error (13) and there is no linked payment record. | Open |
| Restore the route and select **Withhold the payment record from this check** | The order returns, but the service observation is missing. | Open for review |

Withholding drops the observation before verification. It leaves the
simulated call unchanged. Missing, conflicting or unrelated records
cannot verify recovery. The healthy recording belongs to a different
request. The map and timeline still show the original order.

Choose **View check** to reopen the same result. Each approval allows
one check. Reload the page to clear the simulation and try another option.

## Inspect the records

Switch between **Fields** and **JSON** to see the decoded status and the
scrubbed record. Linked records share a trace and refer to the same span
or a direct parent or child. Identifiers are aliases. On narrow screens
select a record to jump to the inspector and use **Back to timeline** to
return. The previous and next buttons also step through the records.

The [builder](../scripts/replay/__init__.py) runs the existing offline
checks on all three recordings before writing the file. If the records
are incomplete, contradictory or mixed, the build exits with a review
request. An earlier HTML file remains a snapshot of its original inputs.
The display includes no fault settings and performs no live investigation.

## Check a build

Run `python -m unittest discover -s tests -v` for the data and packaging
checks. To exercise the page in headless Chrome after building, run
`python tests/check_browser.py google-chrome` or replace `google-chrome`
with the path to the executable. The check exercises each intervention
in a fresh temporary profile using a disposable copy of the page.
