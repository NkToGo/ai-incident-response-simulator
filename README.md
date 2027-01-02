# AI Incident Response Simulator

Two orders fail at checkout. Both alerts name the payment service.
Should the on-call engineer investigate the connection, call the
payments team or ask for more evidence?

## Try the guided incident

**[Open the interactive checkout walkthrough](https://nktogo.github.io/ai-incident-response-simulator/)**
on a phone or desktop. No sign-in or installation required.

Follow one failed order, check a recorded AI suggestion against the
evidence and decide whether to approve a change. Run a fresh test order
to find out if checkout recovered. The simulation runs in your browser
and never charges a customer.

You can also [build the walkthrough for offline use](docs/replay.md#try-the-guided-incident).

## Open the offline replay

From the repository root, run the following command with Python 3.10
or later. Use `python3` if that is the Python command on your system.

```sh
python -m scripts.replay
```

Open **`dist/checkout.html`** in a browser with JavaScript enabled.
Choose **Checkout** to trace three recorded orders or **Shop agent**
to compare tool calls or response times for telescope recommendations.
Both investigations run locally without a server, network or model.

### Follow a checkout

1. Select **Alert only** and switch between **Alert 1** and **Alert 2**.
   Can you tell which request reached payment?
2. Select **Full evidence**. Follow the **Charge** connection or pick a
   timeline entry to inspect its fields, JSON and linked records.
3. On **Alert 1** with full evidence, select **Compare changes**.
   Would restarting payment fix a failed lookup? Preview both options.
   **Approve & apply** changes only the simulation in this tab.
4. Choose **Run recovery check**. Compare the recorded failure with a
   new simulated order. Did payment handle the same call without charging?
   Choose **New simulation** to try the other change or withhold the
   payment record.
5. Reopen the same file in the same browser profile. Expand **Decision
   history** under the routing finding to review a previous approval
   and its check. The replay keeps up to five decisions locally when
   browser storage is available.
6. Switch to **Healthy order** to see a separate recorded test.
   Only the new check can verify recovery in the simulation.

Use Tab to move, Enter or Space to select, and the up and down arrow
keys to follow the timeline. See the [replay guide](docs/replay.md)
for the evidence checks and limits.

> [!TIP]
> **[Compare two checkout alerts with a successful order](cases/payment/README.md)**
>
> Follow three orders recorded in an isolated shop. Reveal the evidence
> and decide who should investigate. No installation required.
>
> **[Try three simulated failures](cases/checkout/README.md)**,
> including a case where the evidence runs out.

## Is the shop agent stuck?

In the offline replay, select **Shop agent** → **Tool calls**. At event **3**, both
requests show two calls to the same tool. How many have returned?
Advance to **5**, **7** and **All**. Open a numbered evidence link
to compare a return with the earlier list for the same telescope.
See the [comparison guide](docs/replay.md#compare-shop-agent-requests)
for the rule and its limits.

## Where did the shopper wait?

Select **Shop agent** → **Response time**. Both shoppers got the same
answer. Compare the totals, then choose **All intervals**. Open the
numbered evidence for request B to see where the extra time went.
Try **Missing interval** and **Clock conflict** to see
[when to ask for better measurements](docs/replay.md#compare-response-times).

## Investigate from the command line

**[Follow a read-only investigation](cases/agent/investigation.md).**
The shopper waited over a second. Can the investigator tell which
call took the time when the last measurement is missing?

```sh
python -m scripts.agent.investigate --case 4
python -m scripts.agent.investigate --case 4 --view incomplete --json
```

The investigator uses a script by default. You can also
[try a local model](cases/agent/investigation.md#try-the-local-model)
on one request. The application checks each proposal against the
evidence the investigator opened.

**[Compare the rules and script offline](docs/agent-comparison.md#rehearse-the-comparison).**
See how many records each opened before asking for the same missing
evidence. The rehearsal uses only the four known requests.

```sh
python -m scripts.agent.compare
```

**[How did the local model compare with the rules?](cases/agent/results.md)**
On ten separate synthetic requests, the rules scored 10/10 and the local
investigator scored 1/10. See which proposals the application blocked
and check the [frozen protocol](docs/agent-comparison.md#verify-the-protocol).

**[Check four shop requests with simple rules](cases/agent/rules.md).**
See which calls deserve attention, then withhold evidence and see
what the engineer needs to check next.

```sh
python -m scripts.agent.rules
python -m scripts.agent.rules --view incomplete
```

The shop agent compares two telescopes in two separate runs.
Both start with two successful lookups. Only one produces an answer.
**[Follow the two requests](cases/agent/README.md)** or stop at event 5
to see where the agent's choices diverge.

```sh
python -m scripts.agent --both --through 5
python -m scripts.agent --both
```

**[Where did the shopper wait?](cases/agent/timing.md)** In two more
runs the agent gives the same answer. Why did one request take almost
a second longer? Start with the totals, then check the time spent on
each model call and recommendation lookup.

```sh
python -m scripts.agent.timing --totals-only
python -m scripts.agent.timing
```

The demo agent executed the lookups with scripted model choices and a
local test service. The timing recordings measure the local simulation.

## Recorded and constructed examples

The [OpenTelemetry demo](cases/checkout/README.md#source) recordings follow
a [successful order](cases/healthy/README.md), a [failed lookup](cases/routing/README.md)
and a [payment error](cases/payment/README.md). Both failures look the same
in the first alert. Check which request reached the payment handler and
which address checkout tried to reach.

The separate set of three failures uses constructed examples.
Both sets use deterministic checks.

## Investigate a failed order

Run the rules with a missing dial record. Look at which checks they
opened and what evidence they ask for next.

```sh
python -m scripts.investigate --order 1 --view no-support
```

See the [investigation guide](docs/investigation.md) to try a conflicting
record or use a read-only local model.

**[Compare the rules and the local investigator](cases/comparison/README.md).**
Across eight views of two recorded failures, the rules scored 8/8.
The model scored 0/8. See why the application blocked even a proposal
that named the right team. The [roadmap](docs/roadmap.md) covers agent
incidents and recovery checks.

## Check the records from the command line

Run these checks from the repository root with the same Python installation.
No extra packages, containers or accounts are required.

```sh
python scripts/verify_case.py --log-only
python scripts/verify_case.py
python scripts/verify_baseline.py
python scripts/verify_incident.py --log-only
python scripts/verify_incident.py
python -m scripts.verify_comparison
python -m scripts.agent.verify_scoring
python -m scripts.agent.verify_protocol
python -m scripts.agent.verify_results
python -m unittest discover -s tests -v
```

To record new orders, see [Reproduce all three outcomes](cases/payment/README.md#reproduce-all-three-outcomes).
