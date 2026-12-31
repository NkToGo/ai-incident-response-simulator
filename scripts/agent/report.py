"""Report all planned slots, including unstarted and interrupted attempts."""

from collections import Counter
from statistics import median


def totals(slots, paired):
    started = [row for row in slots if row["state"] != "unstarted"]
    times = [row["elapsed_ms"] for row in started if row["elapsed_ms"] is not None]
    counts = ("point", "unsupported", "false_alarm", "missed_fault", "missed_referral",
              "unnecessary_referral", "records_examined")
    result = {
        "planned": len(slots),
        "started": len(started),
        "failures": dict(Counter(row["failure"] for row in started if row["failure"])),
        "proposed_referrals": sum((row.get("proposal") or {}).get("decision") == "review"
                                  for row in started),
        "unavailable": sum(len(row.get("unavailable", [])) for row in started),
        "paired_records": sum(row["records_examined"] for row in started if row["pair"] in paired),
        "median_ms": median(times) if times else None,
        "missing_ms": [row["pair"] for row in started if row["elapsed_ms"] is None],
        "missing_counts": [row["pair"] for row in started if "records_examined" not in row],
        **{key: sum(row.get(key, 0) for row in started) for key in counts},
    }
    if slots[0]["method"] != "rules":
        result["reads_requested"] = sum(row.get("reads_requested", 0) for row in started)
        result["turns"] = sum(row.get("turns", 0) for row in started)
    return result


def summarize(slots):
    # A failure that stops before the first read is never evidence of a saving.
    pairs = Counter(row["pair"] for row in slots if row["point"])
    paired = [pair for pair, points in pairs.items() if points == 2]
    methods = {}
    for row in slots:
        methods.setdefault(row["method"], []).append(row)
    return {"both_correct": paired,
            **{name: totals(rows, paired) for name, rows in methods.items()}}


def describe(report):
    lines = ["Development rehearsal | Rules and scripted investigator | No model calls",
             "Pair  Case  View        Rules                  Scripted               Opens (rule/script)"]
    slots = report["slots"]

    def outcome(row):
        if row["failure"] or row["state"] == "unstarted":
            return row["failure"] or row["state"]
        decision = row["decision"]
        if decision == "review":
            decision += "/" + row["proposal"]["request"]
        return decision if row["point"] else decision + " (miss)"

    for rule, script in zip(slots[::2], slots[1::2], strict=True):
        lines.append(f"{rule['pair']:>4}  {rule['case']:>4}  {rule['view']:<10}  "
                     f"{outcome(rule):<21}  {outcome(script):<21}  "
                     f"{rule.get('records_examined', '-'):>5} / {script.get('records_examined', '-')}")
    if not report["complete"]:
        lines.append(f"Incomplete | {report['stop'] or 'last saved state'}")
    summary = report["summary"]
    lines.append(f"\nBoth correct on {len(summary['both_correct'])} pairs")
    for method in ("rules", "scripted"):
        row = summary[method]
        reads = f"{row['records_examined']} inspections"
        if method != "rules":
            reads = (f"{row['reads_requested']} requested, {row['records_examined']} completed, "
                     f"{row['turns']} turns")
        paired = (f"{row['paired_records']} records on those pairs" if summary["both_correct"]
                  else "read comparison unavailable")
        lines.append(f"{method} | {row['point']}/{row['planned']} points | "
                     f"{row['planned'] - row['started']} unstarted | {paired}")
        lines.append(f"  Recorded | {reads}, {row['unavailable']} unavailable")
        latency = f"{row['median_ms']:.4f} ms" if row["median_ms"] is not None else "unavailable"
        lines.append(f"  Median time {latency} | {len(row['missing_ms'])} missing times | "
                     f"{len(row['missing_counts'])} missing counts")
        lines.append(f"  {row['unsupported']} unsupported | {row['false_alarm']} false alarms | "
                     f"{row['missed_fault']} missed faults | {row['missed_referral']} missed referrals "
                     f"| {row['unnecessary_referral']} unnecessary referrals")
        if row["failures"]:
            lines.append("  Failures | " + ", ".join(
                f"{kind} ({count})" for kind, count in row["failures"].items()))
    return "\n".join(lines)
