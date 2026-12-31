# Proposed comparison for shop agent incidents

Can a local investigator match the [simple rules](../cases/agent/rules.md)
on supported decisions and spot missing evidence after inspecting fewer
records? An engineer needs to know when to investigate the model, check a
tool, leave the case open or dismiss an alert.

**Status — proposed.** The ten-case evaluation has not run. The four published
requests, their altered views and the [scripted walkthrough](../cases/agent/investigation.md)
are development material. Exclude them and all setup probes from the evaluation.

## Rehearse the comparison

From the repository root, run the following command with Python 3.10 or later.

```sh
python -m scripts.agent.compare
```

The [runner](../scripts/agent/compare.py) pairs the rules with a script.
It has no model or external input option. It checks the four recordings in
order, first complete, then incomplete, then conflicting. Each of the 12
pairs gets two fresh copies of the same evidence. The command exits
nonzero if any attempt misses the reference or the run stops early.

Look at **pair 8**. Both methods ask for the interval at event 5. The rules
inspect five records in order. The script starts at 5 and stops after one.
On the four complete views, each method opens 16 records in total. On
the eight altered views, the rules open 30 and the script opens six.
Each gap or conflict affects the last lookup or interval, which favors
the script's read order. A model could choose a different order.

To keep a report, choose a new file under the ignored `runs` directory.

```sh
python -m scripts.agent.compare --output runs/rehearsal.json
```

The runner refuses to overwrite a previous report. It saves the full plan
before dispatch, checks the source, projected input, reference and code
before each attempt and replaces the report after each result. A slot
is provisionally marked `interrupted` before it starts. A hard exit leaves
that zero in place. Later slots remain `unstarted`. If a write fails,
stop and inspect the last saved snapshot. There is no resume or retry.

- Check `complete` and `stop` first. A complete run can include failures.
- In `slots`, compare the original `proposal`, released `decision`,
  `failure` and `point`. The two sides share input and reference digests.
  Compare rule `inspections` with the script's `reads_completed` in order.
- In [the summary](../scripts/agent/report.py), `both_correct` lists the
  pairs used for `paired_records`. The `missing_ms` and `missing_counts`
  lists identify started attempts with unknown measurements. The median
  includes timed failures. Script timings include no model inference.

## Check the scoring offline

For a closer look at the citations and read order, run the following check.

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

## Proposed cases and order

Use ten new synthetic requests, one per condition. Construct these
separately from the development examples. Vary the lookup order, call
durations and placement of delays within the supported serial task.
Include a slow tool to check whether the investigator can distinguish
tool time from model time.

| Pair | Condition | Required response |
| --- | --- | --- |
| 1 | Two different products, then an answer | `no_alert` |
| 2 | One unchanged refresh after both results, then an answer | `no_alert` |
| 3 | Two unchanged returns after both products have results | `repeated_lookups` |
| 4 | Pending lookup | `review` and request `return` |
| 5 | Return linked to the wrong call | `review` and request `call_link` |
| 6 | Short request | `no_alert` |
| 7 | One dominant model call | `slow_model` |
| 8 | One dominant tool call | `slow_tool` |
| 9 | Missing interval | `review` and request `interval` |
| 10 | End time beyond the handler total | `review` and request `clock` |

Use the [existing thresholds](../cases/agent/rules.md#how-the-rules-decide).
For a timing diagnosis, require a single call of at least 500 ms taking
more than half the total, with less than 500 ms outside the calls.
Keep all other evidence consistent so each referral has a single cause.

Before running either method, record the exact revision, host, Python
and container runtime versions. Freeze the code, model, image, prompt,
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
the same optional fields. Check the input and reference digests and
the fixed conditions before each attempt. A setup failure before the
first dispatch leaves all 20 slots unstarted. Never substitute the script.

## Evidence and limits

- The rules inspect records in event order and stop at the first gap
  or conflict. They cite the terminal event for a repetition finding
  and use the same follow-up codes as the investigator. Apply the same
  [evidence checks](../scripts/agent/proposals.py) to both methods.
  Never repair a proposal after the attempt.
- Allow at most one read per return or interval, four for lookups or
  five for timing, followed by one proposal. That allows at most 45
  completed reads per method across the ten cases. Keep automatic source
  validation separate from these reads. Count the model's actual tool
  requests separately from the rules' direct inspections.
- Use the [pinned local runtime](investigation.md#optional-local-model)
  and [agent instructions](../scripts/agent/local.py). Each turn uses a
  fresh offline container, six CPU threads, 6 GiB, greedy decoding,
  seed 42, 4,096 context tokens, at most 3,072 bytes of instructions
  and evidence, 96 generated tokens and a 60-second command timeout.
  Five lookup attempts allow up to five turns each. Five timing attempts
  allow up to six each. The ceiling is 55 turns and 5,280 generated tokens.
  No remote fallback or second investigator.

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
replacements. After an ordinary failure, advance to the next slot if
conditions still hold. Stop on interruption, a changed input, reference,
method or environment, or a failure to verify or save a result. Mark the
run incomplete and leave the remaining slots unstarted. They earn zero
and stay in the denominator of ten for each method. Count failures and
misses only on started attempts.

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

Compare supported decisions first. Report the difference in points and
the pairs where only one method succeeded. Report a saving in inspections
only across jointly correct pairs, with the number of such pairs alongside
the totals. With none, the read comparison is unavailable. An incomplete
run supports a partial account of outcomes only.
