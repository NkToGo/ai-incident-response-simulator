# Proposed comparison for shop agent incidents

Can a local investigator match the [simple rules](../cases/agent/rules.md)
on supported decisions and spot missing evidence after inspecting fewer
records? An engineer needs to know when to investigate the model, check a
tool, leave the case open or dismiss an alert.

**Status — proposed.** The comparison has not run. The four published
requests, their altered views and the [scripted walkthrough](../cases/agent/investigation.md)
are development material. Exclude them and all setup probes from scoring.

## Check the scoring offline

From the repository root, run the following command with Python 3.10 or later.

```sh
python -m scripts.agent.verify_scoring
```

The [checker](../scripts/agent/verify_scoring.py) runs the rules and a
**scripted investigator** on the four known requests in all three views.
It compares each proposal with a separate reference and exits nonzero
on a mismatch. It never loads a model. The two
[local model checks](../cases/agent/investigation.md#what-happened-in-two-local-checks)
stay outside this exercise.

Read the last two columns as event numbers in inspection order. A dash
means no optional record was opened. In case 2 with incomplete evidence,
the rule inspects returns 2, 4 and 6. The script starts at the end and
immediately sees a pending lookup at 7. Both cite 7 and ask for its
return. In case 4 with incomplete evidence, opening event 5 counts as
an inspection even though the interval is unavailable.

The [scorer](../scripts/agent/scoring.py) reconstructs the evidence
from the original projection and the recorded reads. A mismatched
request, duplicate completed read or unexplained observation stops
the check. A denied read during an investigation is a recorded failure.
It counts as a request and leaves the completed read count unchanged.

## Cases and order

Use ten new synthetic requests, one per condition. Construct these
separately from the development examples. Vary the lookup order, call
durations and placement of delays within the supported serial task.
Include a slow tool to check whether the investigator can distinguish
tool time from model time.

| Task | Complete observations | Incomplete or conflicting observations |
| --- | --- | --- |
| Five product comparisons | Two lookups for different products · One legitimate refresh · Two unchanged returns after both products have results | Pending lookup · Return linked to the wrong call |
| Five timing records | Short request · One dominant model call · One dominant tool call | Missing interval · End time beyond the handler total |

Before running either method, freeze the code, model, image, prompt,
grammar, limits and scoring below. Seal the ordered input digests and
a separate reference for each case with its required decision, citations
and follow-up. Derive the references from how the cases were constructed.
Reject duplicate inputs after removing identifiers, including matches
to development views. Keep the fixtures closed during development.
Pass neither method the references, generator settings, case labels or
the other method's results.

Run each pair once on the same host, rules first and then the local
investigator. Use fresh state for each attempt. That gives **20 attempts**,
ten per method. Both receive the same validated projection and access to
the same optional fields. Check the input digest before each attempt.

## Evidence and limits

- The rules inspect records in event order and stop at the first gap
  or conflict. They cite the terminal event for a repetition finding
  and use the same follow-up codes as the investigator. Apply the same
  [evidence checks](../scripts/agent/proposals.py) to both methods.
  Never repair a proposal after the attempt.
- Allow at most one read per return or interval, four for lookups or
  five for timing, followed by one proposal. Keep automatic source
  validation separate from these reads. Count the model's actual tool
  requests separately from the rules' direct inspections.
- Use the [pinned local runtime](investigation.md#optional-local-model)
  and [agent instructions](../scripts/agent/local.py). Each turn uses a
  fresh offline container, six CPU threads, 6 GiB, greedy decoding,
  seed 42, 4,096 context tokens, at most 3,072 bytes of instructions
  and evidence, 96 generated tokens and a 60-second command timeout.
  Across ten model attempts the ceiling is 55 turns and 5,280 generated
  tokens. No remote fallback.

## Scoring and failures

Award one point for a supported proposal matching the reference decision,
event numbers and follow-up. Event order in a citation list is immaterial.
A diagnosis or `no_alert` requires all the relevant details and a request
of `none`. For `review`, cite the pending request for `return`, both sides
of a bad `call_link` or the observed event for `interval` or `clock`.

Keep the original proposal and the released decision separate. A blocked
claim earns zero even if the application safely returns `review`.
Denied reads, invalid responses, unsupported claims, invalid referrals,
timeouts, runtime errors and interruptions earn zero. No retries or
replacements. Stop on a changed input, method or environment and record
the remaining attempts as unstarted. Keep all ten slots per method in
the denominator and mark any incomplete run.

Report each pair, score out of ten, unsupported proposals and failures
by type. Count an alert proposed on a healthy case as a false alarm,
including blocked alerts. Count a missed fault or missed referral when
the required supported diagnosis or specific evidence request is absent.
List unnecessary referrals separately.

Report requested and completed reads, unavailable records and model
turns. Compare reads on pairs where both methods earned a point so
early failures cannot appear to save work. Report elapsed milliseconds from
the first snapshot through the decision, including per-turn startup.
Exclude setup and input verification. Give the median over started
attempts with recorded times, including failures, and list missing times.
Retain only structured records. Ten synthetic requests cannot establish
production accuracy.
