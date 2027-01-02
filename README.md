# AI Incident Response Simulator

Find out why checkout failed or why an AI shopping assistant kept a customer waiting.

> [!TIP]
> [![Try it yourself Interactive Demo](docs/interactive-demo.svg)](https://nktogo.github.io/ai-incident-response-simulator/)
>
> **1 guided incident · No&nbsp;installation · No&nbsp;sign-in**<br>
> A shopper can’t buy a telescope. Did the payment service get the
> request? Follow the order and try two fixes.

The test order comes from the [OpenTelemetry demo](cases/checkout/README.md#source).
The AI suggestion is recorded. You can try both fixes in your browser
without placing a real order or charging anyone.

[Example order](cases/routing/README.md) · [Build and test](#build-and-test) · [User guide](docs/replay.md)

## What it does

1. **Follow the order.** Use the map and timeline to see where checkout
   tried to send the payment request and what happened next.
2. **Check the AI’s suggestion.** It points to a routing problem.
   Inspect the failed call it left out of its explanation.
3. **Test a fix.** Approve a simulated change and place a new test order.
   If the payment record is missing, keep the incident open.

In the offline console, you can also investigate a shopping assistant.
See [when it repeated a search](docs/replay.md#compare-shop-agent-requests)
or [which call delayed its answer](docs/replay.md#compare-response-times).

<picture>
  <source media="(max-width: 640px)" srcset="docs/workflow-phone.svg">
  <img src="docs/workflow.svg" alt="A telescope order fails because checkout tries the wrong payment address. Restarting payment leaves the order stuck. Restoring the route lets a test order through. A matching payment record confirms no money was charged.">
</picture>

## Build and test

Use Python 3.10 or later. Run these commands from the repository root.
No extra packages, account or AI model are required.

```sh
python -m scripts.replay
python -m unittest discover -s tests -v
python -m scripts.walkthrough
```

Open `dist/checkout.html` for the full console or `dist/walkthrough/index.html`
for the guided incident. Both work offline in a browser with JavaScript enabled.

## Documentation

- [Compare two failed orders with a successful one](cases/payment/README.md) and [try three practice cases](cases/checkout/README.md)
- [Verify a fix](docs/replay.md#verify-recovery) and [reopen a saved decision](docs/replay.md#reopen-a-decision)
- [Investigate checkout](docs/investigation.md) or [a shopping assistant](cases/agent/investigation.md) from the command line
- Compare rules with a local AI model on [checkout failures](cases/comparison/README.md) and [shopping assistant requests](cases/agent/results.md)
- [Check the recordings offline](docs/replay.md#check-the-recordings-offline) · [Scope and limitations](docs/roadmap.md)
