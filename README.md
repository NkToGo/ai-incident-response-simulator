# AI Incident Response Simulator

Three customers try to check out. All three orders fail, and the checkout
log names the same payment service. Should the on-call engineer investigate
the connection, call the payments team or ask for more evidence?

> [!TIP]
> **[Investigate the three failed orders](cases/checkout/README.md)**
>
> Compare the address checkout logged with the one it actually tried.
> Reveal the findings in your browser. No installation required.
>
> **[Follow a successful test order](cases/healthy/README.md)** to see
> what evidence shows that payment received the call.

## What you can try

Start with the same two log fields for every order. Then add the connection
and payment records for each attempt. One request went to the wrong address.
Another reached the payment service and returned an error. For the third,
there is too little evidence to choose a cause.

The three failures are constructed examples based on the
[OpenTelemetry demo](cases/checkout/README.md#source). The successful
order was recorded in an isolated copy of that shop. Replay both examples
offline without making payments or changing services. The
[roadmap](docs/roadmap.md) covers the graphical investigation console,
local AI investigator and recovery checks.

## Run and test

Use Python 3.10 or later from the repository root. No extra packages,
containers, accounts or model downloads are required.

```sh
python scripts/verify_case.py --log-only
python scripts/verify_case.py
python scripts/verify_baseline.py
python -m unittest discover -s tests -v
```

Use `python3` if that is the Python command on your system.
To record a new order, see [Run the local shop](cases/healthy/README.md#run-the-local-shop).
