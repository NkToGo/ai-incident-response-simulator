# Can the investigator explain the wait?

A shopper waited 1,090.671 ms for a comparison. The shop agent requested
two lookups and answered. Did the model take most of that time, did the
recommendation service keep it waiting, or did the delay fall between calls?

From the repository root, try the same recorded request twice with
Python 3.10 or later.

```sh
python -m scripts.agent.investigate --case 4
python -m scripts.agent.investigate --case 4 --view incomplete --json
```

The **shop agent** ran the comparison in an isolated shop with scripted
model replies. A separate **read-only investigator** uses a script to
inspect that recording, starting at the last event. Both commands work
offline without a model.

- With all five intervals, the investigator cites event 5. The final
  model call took 1,002.066 ms. This delay was [simulated locally](timing.md).
- With the same total but no final interval, look at `observations.events`.
  Event 5 has `"span": null`. The investigator asks for its start and end
  times. The other four events have no `span` field because it stopped
  without opening them. The case stays open.

## Follow the evidence

Omit `--case` to see all four requests. Try `--view conflict` to introduce
a contradiction in a copy. Event numbers start at 1 for each request.

| Case | Complete recording | What requires review in the conflicting view? |
| --- | --- | --- |
| 1 · [Two lookups](comparison.json) | The shop agent compared two products and answered. | Return 4 points to call 1 instead of 3. |
| 2 · [Four lookups](comparison-b.json) | Returns 6 and 8 repeat the lists from 2 and 4. The agent stopped. | Return 8 points to call 1 instead of 7. |
| 3 · [Short wait](timing-a.json) | The entire request took 127.194 ms. | Event 5 ends after the handler returned. |
| 4 · [Long wait](timing-b.json) | The final model call accounts for most of the delay. | Event 5 ends after the handler returned. |

The application [checks each original request](../../scripts/agent/evidence.py)
and uses the same observations as the [simple rules](rules.md). It supplies
the ordered event types and either the products and lookup requests or the
handler duration. The investigator receives no recording identifiers, view
labels, fault settings or rule findings.

A read such as `{"read":4}` opens one event's return details or timing.
Each can be read once, in any order. That permits up to four reads for
lookups or five for timings, then one final response. A requested lookup
without a return is already visible in the event sequence. Try
`--case 2 --view incomplete` to see why event 7 needs a follow-up.

## What prevents a lucky guess?

In a Python prompt at the repository root, propose the right call before
opening any measurements.

```python
from scripts.agent.investigate import investigate

def guess(observations):
    return '{"decision":"slow_model","cite":[5],"request":"none"}'

result = investigate(4, "complete", guess)
print(result["proposal"], result["failure"], result["decision"])
```

The [investigation](../../scripts/agent/investigate.py) retains the proposal,
marks it as `unsupported` and returns `review`. The [application checks](../../scripts/agent/proposals.py)
require all relevant details before accepting a diagnosis or clearing an
alert. For lookups, cite each linked return and the outcome. For timings,
cite the single dominant interval or all five intervals for `no_alert`.

A valid referral can stop early. Cite the pending request for `return`,
both sides of a conflicting `call_link`, or the affected event for a
missing `interval` or conflicting `clock`. Only a supported referral
returns `review` with no failure.

Denied reads, invalid actions, unsupported claims and runtime failures
stop the investigation without a retry. The command exits nonzero on
failure. The JSON report includes the read order and any structured
proposal, and omits raw replies. These examples test the investigation
workflow. They do not measure an AI model's accuracy.

## Try the local model

Follow the [local model setup](../../docs/investigation.md#optional-local-model)
for the pinned Qwen weights and llama.cpp image. Select one request with
`--case` and replace the example path. The recording stays fixed. The
model takes the investigator's role and chooses which events to open.

```sh
python -m scripts.agent.investigate --case 2 --model "../Qwen3-4B-Instruct-2507-Q4_K_M.gguf" --json
python -m scripts.agent.investigate --case 4 --view incomplete --model "../Qwen3-4B-Instruct-2507-Q4_K_M.gguf" --json
```

Check `investigator` for `local` and follow `reads_completed` in order.
Compare `proposal`, `decision` and `failure` even if the command exits
nonzero. A blocked guess keeps the case open. A setup failure stops the
command without switching to the script.

The [agent instructions and grammar](../../scripts/agent/local.py) use
the current evidence with event numbers added as `n`. The grammar offers
unread events and the decision and follow-up options for the task.
The model must choose its own citations. The application checks them
even when the response has valid JSON syntax.

Each turn starts a fresh offline container, loads the weights and can
take up to 60 seconds for the model command. Allow for up to five turns
for lookups or six for timings, plus setup and cleanup.

### What happened in two local checks?

We ran each example above once using the pinned local model on CPU.

| Known example | What the local model did | Application decision |
| --- | --- | --- |
| Case 2, complete | Opened all four returns but proposed `no_alert`, citing the lookup requests at 1, 3, 5 and 7. | Blocked the unsupported proposal. The request stayed open. |
| Case 4, incomplete | Checked all five events, cited event 5 and asked for its missing start and end times. | Accepted the request for evidence. |

Both cases ended in `review`. Only the second had a supported proposal.
These checks establish that the model can use the interface. They do
not estimate accuracy. The [frozen comparison](../../docs/agent-comparison.md)
excludes both examples. See the [results on ten separate requests](results.md)
for the comparison with the rules.
