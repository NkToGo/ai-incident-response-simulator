# AI Incident Response Simulator

Investigate a failed checkout, a missing answer or a slow reply from an AI shopping assistant.

> [!TIP]
> [![Try it yourself Interactive Demo](docs/interactive-demo.svg)](https://nktogo.github.io/ai-incident-response-simulator/)
>
> **3 guided incidents · No&nbsp;installation · No&nbsp;sign-in**<br>
> Pick a shopper’s problem, follow the evidence and try a change.

The [test order](cases/checkout/README.md#source) comes from the OpenTelemetry demo.
The [assistant requests](cases/agent/README.md) come from scripted shop tests.
The browser simulates your changes without calling a live model or charging anyone.

[Example order](cases/routing/README.md) · [Build and test](#build-and-test) · [User guide](docs/replay.md)

## What it does

1. **Failed checkout.** Did the payment service get the request? Check the call
   the AI missed in its explanation, try two fixes and follow a new test order.
2. **No answer.** The assistant searched four times. Compare the results and
   decide when it had enough information to recommend one accessory.
3. **Slow reply.** Two shoppers got the same answer. Find the slowest call
   and estimate which change could bring the wait below a quarter of a second.

The full offline console lets you inspect [each search](docs/replay.md#compare-shop-agent-requests)
and [each call’s timing](docs/replay.md#compare-response-times). Here’s how the checkout case works.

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
for the three guided incidents. Both open in dark mode and work offline with JavaScript enabled.

## Documentation

- [Compare two failed orders with a successful one](cases/payment/README.md) and [try three practice cases](cases/checkout/README.md)
- [Verify a fix](docs/replay.md#verify-recovery) and [reopen a saved decision](docs/replay.md#reopen-a-decision)
- [Investigate checkout](docs/investigation.md) or [a shopping assistant](cases/agent/investigation.md) from the command line
- Compare rules with a local AI model on [checkout failures](cases/comparison/README.md) and [shopping assistant requests](cases/agent/results.md)
- [Check the recordings offline](docs/replay.md#check-the-recordings-offline) · [Scope and limitations](docs/roadmap.md)
