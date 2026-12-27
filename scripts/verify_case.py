"""Investigate three simulated checkout failures using local evidence."""

import argparse
import json
from pathlib import Path


CASE = Path(__file__).resolve().parents[1] / "cases/checkout"


def load_case():
    facts = json.loads((CASE / "source.json").read_text(encoding="utf-8"))
    orders = json.loads((CASE / "orders.json").read_text(encoding="utf-8"))
    return facts, orders


def investigate(order, configured, *, log_only=False):
    """Return a suggested next check and the reason. Never apply a change."""
    if order.get("server.address") != configured:
        return "Review", "Check the configured payment address for this deployment."
    if log_only:
        return "Review", "The logged address alone cannot establish where the request went."

    attempt = order.get("attempt")
    connection = order.get("connection")
    payment = order.get("payment")
    if not isinstance(attempt, str) or not attempt.strip():
        return "Review", "Find the checkout attempt ID before joining records."
    for record in (connection, payment):
        if record is None:
            continue
        if not isinstance(record, dict) or record.get("attempt") != attempt:
            return "Review", "Collect records for the same checkout attempt."

    if connection is None:
        return "Review", "Request the connection trace for this attempt."
    target = connection.get("target")
    result = connection.get("result")
    if not isinstance(target, str) or not target.strip():
        return "Review", "Find the destination used by the connection."
    if result == "lookup failed":
        if payment is not None:
            return "Review", "A failed lookup conflicts with a payment record. Check for retries."
        if target != configured:
            return "Check routing", f"Lookup failed for {target}. Checkout logged {configured}."
    if result == "connected" and target == configured:
        error = payment.get("error") if payment else None
        if isinstance(error, str) and error.strip():
            return "Check payment handling", f"Payment received this attempt and reported '{error}'."
        return "Review", "Check the payment result. A connection alone cannot explain the failure."
    return "Review", "Check the connection details. Neither known failure fits."


def observations(order):
    """Display the original records separately from the finding."""
    for label, key in (("Connection", "connection"), ("Payment", "payment")):
        record = order.get(key)
        if record is None:
            yield f"  {label} | No record available"
        elif not isinstance(record, dict):
            yield f"  {label} | Invalid record"
        else:
            values = " | ".join(f"{field}={value}" for field, value in record.items())
            yield f"  {label} | {values}"


def report(facts, orders, *, selected=None, log_only=False):
    view = "checkout log only" if log_only else "all available evidence"
    lines = [f"Simulated checkout | {view}"]
    names = orders if selected is None else [selected]
    for name in names:
        order = orders[name]
        field = facts["logged_field"]
        decision, reason = investigate(order, facts["configured_address"], log_only=log_only)
        lines.append("")
        lines.append(f"Order {name} | {facts['checkout_failure']} | {field}={order[field]}")
        if not log_only:
            lines.append(f"  Checkout attempt | {order['attempt']}")
            lines.extend(observations(order))
        lines.append(f"  {decision} - {reason}")
    return "\n".join(lines)


def main():
    facts, orders = load_case()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", choices=orders, help="Show just one simulated order")
    parser.add_argument("--log-only", action="store_true", help="Hide connection and payment records")
    args = parser.parse_args()
    print(report(facts, orders, selected=args.order, log_only=args.log_only))


if __name__ == "__main__":
    main()
