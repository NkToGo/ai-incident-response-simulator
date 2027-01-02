# First release

An on-call engineer needs to know why a customer action failed, what
evidence supports the next move and whether the intervention worked.
The simulator covers a small set of reproducible service and AI agent
incidents in an isolated shop. The engineer can also leave an incident
open when the evidence is inconclusive.

Start with the [three guided incidents](replay.md#try-the-guided-incidents) or
[open the full console offline](replay.md#open-the-full-console).
The [checkout comparison](../cases/comparison/README.md) and
[shop agent results](../cases/agent/results.md) show how the rules and
local investigator performed on the recorded cases.

## 1. Investigate a failed checkout

Start with the [three orders](../cases/checkout/README.md). Extend the
offline example to replay a healthy checkout and two known failures.
Capture traces, logs and metrics from a pinned, isolated
[OpenTelemetry demo](https://opentelemetry.io/docs/demo/feature-flags/).
Record the exact service versions. Retain only the synthetic observations
needed for replay. Keep the fault controls and answer key separate.

Build the first graphical service map and incident timeline. Link an
observation to the request that produced it. Gather mandatory records in
the application. Let a read-only local AI investigator choose additional
checks, cite evidence and request missing information. Run a small
comparison with simple rules early.

**Acceptance** — Reproduce the two faults and a healthy control. Show
how the answer changes when evidence is withheld or contradicts another
record. Verify that unrelated requests cannot be joined. Compare the
investigator and rules on the same fixed inputs, counting unsupported
claims, referrals, failures, latency and tool calls. Keep replay usable
without a model or a running cluster.

## 2. Diagnose service and agent incidents

Add a slow model response and an agent repeatedly requesting tools.
Include legitimate multi-step work that looks similar. Distinguish the
shop's agent under investigation from the read-only investigator. Show
the affected requests, the order of events, competing explanations and
the evidence for each. Distinguish a requested tool call from a completed
one.

**Acceptance** — Compare with simple timing and repetition rules.
Freeze the cases, scoring criteria, tool limits and retry policy before
testing on separate unseen incidents. Record every outcome, including
false alarms, unsupported diagnoses and missed escalations. Introduce a
second investigator only if a separate comparison demonstrates a benefit.

## 3. Verify recovery and deliver the console

Compare interventions, require operator approval and apply only a
permitted change in the isolated simulation. Run an independent check
of a fresh customer action and the affected service. Show the evidence
before and after, keep failed recoveries open and reopen saved decisions
after a restart.

**Acceptance** — Test a successful intervention, an ineffective one,
missing evidence, stale approvals and duplicate submissions. Verify a
fresh installation and keyboard use. Provide a short public walkthrough
with desktop and phone layouts. Identify synthetic cases, recorded AI
outputs and live local calculations. The public walkthrough must work
without accounts, credentials or control of a running environment.

Production access, real payments, customer notifications and changes
to external services are outside this release.
