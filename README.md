# AI Incident Response Simulator

Two orders fail at checkout. Both alerts name the payment
service. Should the on-call engineer investigate the connection, call
the payments team or ask for more evidence?

> [!TIP]
> **[Compare two checkout alerts with a successful order](cases/payment/README.md)**
>
> Follow three orders recorded in an isolated shop. Reveal the evidence
> and decide who should investigate. No installation required.
>
> **[Try three simulated failures](cases/checkout/README.md)**,
> including a case where the evidence runs out.

## What you can try

The [OpenTelemetry demo](cases/checkout/README.md#source) recordings follow
a [successful order](cases/healthy/README.md), a [failed lookup](cases/routing/README.md)
and a [payment error](cases/payment/README.md). Both failures look the same
in the first alert. Check which request reached the payment handler and
which address checkout tried to reach.

The separate set of three failures uses constructed examples. Replay
either set offline without making payments or changing services. The
[roadmap](docs/roadmap.md) covers the graphical investigation console,
local AI investigator and recovery checks.

## Run and test

Use Python 3.10 or later from the repository root. No extra packages,
containers, accounts or model downloads are required.

```sh
python scripts/verify_case.py --log-only
python scripts/verify_case.py
python scripts/verify_baseline.py
python scripts/verify_incident.py --log-only
python scripts/verify_incident.py
python -m unittest discover -s tests -v
```

Use `python3` if that is the Python command on your system.
To record new orders, see [Reproduce all three outcomes](cases/payment/README.md#reproduce-all-three-outcomes).
