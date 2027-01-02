# Investigate recorded shop requests

## Try the guided incidents

[Open the walkthrough](https://nktogo.github.io/ai-incident-response-simulator/)
in a browser with JavaScript enabled. No account is required.

For an offline copy, run `python -m scripts.walkthrough` from the repository
root with Python 3.10 or later. Open `dist/walkthrough/index.html`.
You can copy this file by itself. The walkthrough keeps choices in this
tab and leaves the full console's decision history alone. Both pages open
in dark mode even when the device uses a light theme.

Choose **Failed checkout**, **No answer** or **Slow reply** at the top.
Switching incidents clears the walkthrough's pending decisions. **Start
over** returns to the first question of the current case.

### Failed checkout

1. A shopper's order failed. Decide what the [two alert fields](../cases/routing/README.md)
   tell you about payment. Pick an answer to reveal the outgoing call.
2. Compare the configured address with the actual destination. Open
   **Inspect records** to match the lookup failure to the call.
   The [recorded AI proposal](../cases/comparison/README.md) came from
   a read-only model with access to the full case. It read the outgoing
   call but omitted it from its citations and asked for the destination
   while proposing a diagnosis. The application blocked that proposal.
3. Preview a change. Choose **Keep open** to leave without changing
   anything or **Approve simulated change** to apply it in this tab.
   **Run test order** checks a fresh simulated order. Try withholding
   the payment record to see why an order alone cannot verify recovery.
   **Try another change** returns to the recorded failure.

The builder checks the pinned synthetic order and replays the model's
[recorded choices](../cases/comparison/outcomes.csv) from pair 1 through
the citation checks. The browser runs the same [change options](../scripts/replay/routing.js)
and [recovery check](../scripts/replay/verification.js) as the full console.
It makes no model calls and sends no order or payment outside the page.

### No answer

A shopper asked for an accessory recommended for both telescopes. Choose
what the assistant's error tells you, then match the [four searches](../cases/agent/README.md)
to their returns. Try searching again, sending the first list or selecting
only the shared item. Compare the simulated reply with a separate successful
recording. **Inspect records** shows the data behind each comparison.

### Slow reply

Start with the [two response times](../cases/agent/timing.md). Reveal the
calls and compare the time spent planning the searches, searching, preparing
the reply and doing everything else. Try instant searches, a faster final
call or halving the time for that call. Each estimate replaces just the
selected duration in request B and holds everything else constant.
The 250 ms target is for practice. The page makes no new measurements.

## Open the full console

Run `python -m scripts.replay` from the repository root with Python 3.10
or later. Open `dist/checkout.html` locally. You can move the finished
file to another computer. Rebuild it after changing the source or recordings.

Choose **Checkout** to inspect orders or **Shop agent** to compare recordings.
The top bar also opens the **No answer** and **Slow reply** exercises directly.
Practice choices leave the current checkout, its saved decisions and the
agent comparison unchanged. Only the recorded routing failure offers
checkout recovery controls.

## Compare shop agent requests

Choose **Shop agent** → **Tool calls**. Each request asks which suggestion appears on
both telescope lists. The shop agent used scripted choices and a local
test service. The [two recordings](../cases/agent/README.md) contain
the requests, returns and handler outcomes. The separate read-only
investigator took no part in these runs.

| Show through event | What to check |
| --- | --- |
| **3** | Both requests show two lookups and one return. The second lookup asks about a different telescope. Its completion is still unknown. |
| **5** | A answers with Lens Cleaning Kit. B asks for Starsense Explorer again. A new request alone cannot show whether the list changed. |
| **7** | B has four requests and three returns. Event 6 matches event 2. Look for the return for event 7. |
| **All** | Check A's answer against both lists. In B, event 8 matches event 4. All four calls returned before the handler stopped at event 9 with error 500 and no answer. |

Select an evidence number to open its event. Follow the links between
the request, its return and any identical earlier result. Each link stays
inside one shop request. Tab moves between controls. Enter or Space
opens an event. Up and down move between events in the same recording.
Home and End move to the first and last visible events.

The [repetition rule](../cases/agent/rules.md) runs at build time on
the visible events for each stop. A finished request stays at its last
event. Two unchanged returns after both lists arrived support checking
the agent's stopping condition. Successful returns weigh against retries
after a tool failure. The evidence cannot explain why the agent asked
again. The page makes no model or tool calls.

## Compare response times

Choose **Shop agent** → **Response time** for a [different pair of
requests](../cases/agent/timing.md). Both shoppers got the Lens Cleaning
Kit after two successful lookups. The scripted agent used a local test
service. These measurements describe the simulation only.

1. Start with **Totals only**. B spent 963.477 ms longer inside the
   handler. The two bars use the same scale. The totals alone cannot
   tell you which part of the handler took longer.
2. Select **All intervals**. Compare B minus A for model calls, tool
   calls and gaps. Gaps cover all time outside the five serial calls,
   including setup. The tool calls took 4.259 ms less in B.
3. Open evidence **5** for request B. The last model call took
   1,002.066 ms in B and 0.241 ms in A. Its increase exceeds the
   overall difference because the earlier calls and gaps took less
   time. Open any event to check the offsets in milliseconds and the
   underlying record in microseconds. Each clock starts at its own
   handler's entry. Up, Down, Home and End move between event pairs.
4. Try **Missing interval** or **Clock conflict**. These practice
   views remove the last interval or put its end one microsecond past
   the handler's return in both requests. Earlier calls stay visible.
   The page withholds the breakdown and the [timing rule](../cases/agent/rules.md)
   asks for a measurement or a clock check. The original recordings
   stay in the file.

The builder checks each recording and runs the rule separately on
each view with intervals. The browser calculates durations, gaps and
changes from the selected evidence. Selecting **Tool calls** restores
the other pair at its previous event.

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
receives and returns success without charging. The test runs in memory.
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

Choose **View check** to reopen the active result. Each approval allows
one check. Choose **New simulation** for a fresh comparison starting at
the recorded failure. The previous decision stays in history.

## Reopen a decision

Close the browser and reopen the same file in the same profile. Choose
**Alert 1** and **Full evidence**. Expand **Decision history** below
the routing finding and select a row. The time is the local approval time.
The ID identifies the test request, or the decision if no check ran.

History keeps the five most recent approvals for this recording, newest
first. A check updates its approval in place. Previews and cancelled
choices stay out of history. An approval saved without a check remains
unverified. Reopening is read-only. It never applies a change or runs
another checkout. Use **New simulation** and approve again to run a
new test.

The [history reader](../scripts/replay/history.js) compares the saved
source observations with the packaged recording. It reconstructs the
permitted change and reassesses the saved request and observations.
It skips stale, duplicate or inconsistent entries and shows a warning.
Valid entries remain available. A new approval replaces skipped data.

The page uses browser local storage for this synthetic recording,
approval IDs and times, action choices and test results. Moving the file,
switching profiles or clearing browser data can make history unavailable.
If the browser blocks storage or a save fails, a warning appears and new
work stays in the current tab. A conflicting save in another tab can
also trigger this fallback. Finish the current review before reloading.
The local history is a training aid. Anyone with access to the profile
can change its contents.

## Inspect the records

Switch between **Fields** and **JSON** to see the decoded status and the
scrubbed record. Linked records share a trace and refer to the same span
or a direct parent or child. Identifiers are aliases. On narrow screens
select a record to jump to the inspector and use **Back to timeline** to
return. The previous and next buttons also step through the records.

The [builder](../scripts/replay/__init__.py) checks all three orders and
all four pinned shop agent recordings before writing the file. If the records
are incomplete, contradictory or mixed, the build exits with a review
request. An earlier HTML file remains a snapshot of its original inputs.
The display includes no fault settings and performs no live investigation.

## Check a build

Run `python -m unittest discover -s tests -v` for the data and packaging
checks. To exercise the page in headless Chrome after building, run
`python tests/check_browser.py google-chrome` or replace `google-chrome`
with the path to the executable. The checks use disposable profiles
and a copy of the page. They include closing and relaunching Chrome
with the same profile, invalid records and unavailable storage.
After building both pages, add `--walkthrough` to the browser command
to exercise all three guided incidents as well.

## Check the recordings offline

Run these checks from the repository root with Python 3.10 or later.
Compare the alert alone with the full record for the [practice cases](../cases/checkout/README.md)
and the [recorded orders](../cases/payment/README.md).

```sh
python scripts/verify_case.py --log-only
python scripts/verify_case.py
python scripts/verify_baseline.py
python scripts/verify_incident.py --log-only
python scripts/verify_incident.py
```

Check the [checkout comparison](../cases/comparison/README.md), the
[shop agent scoring rules and protocol](agent-comparison.md) and the
[recorded results](../cases/agent/results.md). These commands use the
saved evidence and require no model or running shop.

```sh
python -m scripts.verify_comparison
python -m scripts.agent.verify_scoring
python -m scripts.agent.verify_protocol
python -m scripts.agent.verify_results
```

## Publish the walkthrough

The [verification workflow](../.github/workflows/verify.yml) tests both
pages on pushes and pull requests. Publication requires a manual run
with **GitHub Actions** selected as the source in **Settings** → **Pages**.

1. Check the intended commit on `main`. In GitHub, open **Actions** →
   **Verify checkout investigation** → **Run workflow**.
2. Select `main`, check **Publish the verified walkthrough to GitHub Pages
   from main** and run the workflow. Confirm the run shows the intended
   commit and that both `verify` and `deploy` pass. The workflow copies only
   the tested `dist/walkthrough/index.html` into the Pages artifact.
   The full console stays local.
3. Compare the public file's SHA-256 with the value in **Stage only the
   tested walkthrough** for that run. On Linux, use the command below.

```sh
curl -fsS https://nktogo.github.io/ai-incident-response-simulator/ | sha256sum
```

Open the public page signed out. Use the keyboard on desktop and repeat
on a narrow touch screen. Answer the alert, preview a change and choose
**Keep open**. Confirm that nothing changed. Select **Try another change**
between attempts and approve each change before running a test order.

| Change | Payment record | Expected result |
| --- | --- | --- |
| Restart payment | No call reaches payment | Incident still open |
| Restore the route | Withheld from the check | Incident still open |
| Restore the route | Matches the test order and confirms no charge | Recovery verified |

In **No answer**, compare sending the first list with sending the shared
item. Only the shared item should match the recorded reply. In **Slow reply**,
instant searches should miss the practice target. Using A's final call time
should bring the estimate below it. Reload and check that the original
checkout alert returns.
