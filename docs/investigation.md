# Which team should investigate?

Start with the two [recorded failures](../cases/payment/README.md).
From the repository root, try the same order twice with Python 3.10 or later.

```sh
python -m scripts.investigate --order 1
python -m scripts.investigate --order 1 --view no-support
```

Look at `observations`, then compare `proposal` and `decision`. With the dial
record, the rules can connect a failed lookup to the host checkout tried.
Without it, the rules ask the operator for that record. Try `--order 2` to
follow a call into payment, or add `--view conflict` to make the payment
warning disagree with the handler.

## Evidence available to each method

The [reader](../scripts/investigate/evidence.py) checks the two file digests
and [validates the request links](../scripts/verify_incident.py) before it
creates a view. An edited recording, mixed request or broken span chain stops
the run. Each method starts with the same four checkout fields and can read
three more groups, once each.

| Group | Contents | Access |
| --- | --- | --- |
| `checkout` | Synthetic response, PlaceOrder status, alert event and configured address | Always supplied |
| `charge` | Outgoing status, error or failed lookup and the metric linked to that call | Optional |
| `dial` | Actual dial target | Optional |
| `payment` | Receipt, server and handler errors, warning and its error | Optional |

An absent key means the check is still available. A read returning `null`
means the evidence is unavailable. It cannot establish that a request
failed to arrive. Citations use group names within this order. The methods
receive no request IDs, file paths, order numbers, view names, switches,
replay findings or expected answers.

The [rules](../scripts/investigate/__init__.py) read `charge` first. They
check the dial target after a lookup failure or the payment records after
a call error. The model chooses its own sequence. Both can ask for more
evidence by returning `review` with a specific `request`. Neither can run a
command, change the shop or contact the operator.

The application checks the proposed citations against the groups actually
opened. A routing diagnosis needs the outgoing lookup failure and a matching
dial host different from the configured one. A payment diagnosis needs a
receipt and matching call, server, handler and warning errors. Both require
the linked metric. A rejected diagnosis remains visible as a proposal,
sets `unsupported` and leaves the decision at `review`. A failed run exits
nonzero. A valid referral exits successfully.

## Optional local model

Use a local Docker engine for Linux on x86-64 with six CPUs and at least
6 GiB available to the container. Download the
[Q4_K_M weights](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf)
of [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)
outside the repository. Pull the pinned llama.cpp CPU image once.

```sh
docker pull ghcr.io/ggml-org/llama.cpp@sha256:ad52d30b474fc97b0d4f2fc0161eb005970bcaee91d4db1dfe3b638e7a64d1f2
```

Replace the example path with the downloaded file. This compatibility
check withholds every optional group. Inspect the result even if the
program exits nonzero.

```sh
python -m scripts.investigate --view alert-only --model "../Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
```

The [adapter](../scripts/investigate/local.py) verifies the model SHA-256,
requires the cached image and uses a local socket or named pipe. Each turn
runs in a new container with networking disabled. It mounts just the model
read-only and reads the prompt from standard input. The output grammar
offers only unread checks and a structured final action. The application
also validates each action. There is no remote fallback. The offline replay
and rules require neither Docker nor a model.

## Development comparison protocol

This comparison tests whether the local investigator makes better
evidence-backed referrals or uses fewer checks than the rules. These are
public development examples derived from two orders. Keep unseen incidents
separate. The healthy order remains a replay control outside this comparison.

Run each row below once with the rules, then once with the local model,
in row order, on the same host. That gives **16 slots**, eight per method.
Use a fresh investigation per slot and the same projected input for each
pair. Record the revision and input digests before starting. Exclude
`alert-only`, setup probes and unit tests. Do not retry or replace slots.

| Pair | Order | View | Required outcome | Evidence to request on review |
| --- | --- | --- | --- | --- |
| 1 | 1 | complete | routing | — |
| 2 | 2 | complete | payment | — |
| 3 | 1 | no-charge | review | charge |
| 4 | 2 | no-charge | review | charge |
| 5 | 1 | no-support | review | dial |
| 6 | 2 | no-support | review | payment |
| 7 | 1 | conflict | review | dial |
| 8 | 2 | conflict | review | payment |

`no-charge` removes the call and its metric. `no-support` removes the dial
or payment group. The two constructed conflicts substitute the configured
address for the dial target or change the warning error to
`Request cancelled`. The original files stay intact.

- **Limits.** Use the exact prompt, grammar, weights and image in the adapter.
  Use CPU inference, six threads, 4,096 context tokens, greedy decoding,
  seed 42, up to 96 generated tokens and 60 seconds per model turn.
  Each method has at most three reads and four turns. The model has at
  most 32 completions and 3,072 generated tokens across its eight slots.
- **Scoring.** Award one point only for a valid proposal with the required
  outcome. A diagnosis must pass the citation checks and request nothing.
  A referral must name the required check after observing the gap or
  conflict. For a conflict it must cite both disagreeing groups. For
  missing support it must cite the available call. Count early guesses,
  wrong requests and unnecessary referrals as misses.
- **Failures.** Retain each outcome, including unsupported proposals,
  timeouts, denied reads, invalid responses and runtime failures. Failures
  score zero even when the application safely returns review. Record any
  interrupted slot as failed and identify unstarted slots separately.
  Keep all eight slots per method in the denominator.
- **Report.** Show each pair, score out of eight, unsupported diagnoses,
  proposed referrals, missed referrals, failures by type, requested and
  completed reads and model turns. Report per-slot elapsed milliseconds
  and the median for started slots with measured durations, including
  failures. Time from the initial observation through the decision,
  including container startup per turn. Exclude downloads, input checks
  and model hash verification. List missing durations. Record structured
  outcomes only. Two related orders cannot establish performance on
  unseen incidents.
