"""A bounded read-only investigation of one synthetic checkout."""

import json
import subprocess
import time

from .evidence import CHECKS


def rules(observations):
    """Ask for the call, then corroborate its lookup or handler error."""
    seen = json.loads(observations)
    if "charge" not in seen:
        return '{"read":"charge"}'
    call = seen["charge"]
    if call is None:
        return json.dumps({"decision": "review", "cite": ["checkout"], "request": "charge"})

    lookup = call.get("lookup_failed")
    check = "dial" if lookup else "payment"
    if check not in seen:
        return json.dumps({"read": check})
    support = seen[check]
    decision = "review"
    if support and lookup:
        if support["target"].split(":")[0] == lookup:
            decision = "routing"
    elif support and all(support[key] == call["error"]
                         for key in ("server_error", "handler_error", "warning_error")):
        decision = "payment"
    return json.dumps({"decision": decision, "cite": [key for key in seen if seen[key]],
                       "request": check if decision == "review" else "none"})


def supported(proposal, seen):
    """Check proposed diagnoses against cited observations, never against a case key."""
    cites = set(proposal["cite"])
    if not {"checkout", "charge"} <= cites or not seen["charge"]:
        return False
    call = seen["charge"]
    if call["metric_count"] != 1 or call["metric_grpc"] != call["grpc"]:
        return False
    if proposal["decision"] == "routing":
        if "dial" not in cites or not seen["dial"]:
            return False
        host = seen["dial"]["target"].partition(":")[0]
        configured = seen["checkout"]["server.address"].partition(":")[0]
        return call["grpc"] == 14 and host == call.get("lookup_failed") and host != configured

    payment = seen.get("payment")
    return ("payment" in cites and bool(payment) and call["grpc"] == 2
            and payment["receipt"] == "Charge request received"
            and payment["warning"] == "Payment request failed"
            and payment["server_error"] == payment["handler_error"]
            == payment["warning_error"] == call.get("error"))


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate action field.")
    return dict(pairs)


def investigate(groups, choose):
    """Send only opened groups. Keep proposed and released outcomes separate."""
    started = time.perf_counter_ns()
    seen = {"checkout": groups["checkout"]}
    result = {"observations": seen, "reads_requested": 0, "reads_completed": [],
              "turns": 0, "proposal": None, "unsupported": False, "decision": "review"}

    def finish(failure=None):
        result["failure"] = failure
        result["elapsed_ms"] = (time.perf_counter_ns() - started) / 1_000_000
        return result

    while True:
        result["turns"] += 1
        try:
            reply = choose(json.dumps(seen, separators=(",", ":")))
            if not isinstance(reply, str) or len(reply) > 512:
                return finish("invalid action")
            action = json.loads(reply, object_pairs_hook=unique_fields)
        except (TimeoutError, subprocess.TimeoutExpired):
            return finish("timeout")
        except (OSError, subprocess.SubprocessError):
            return finish("local runtime")
        except ValueError:
            return finish("invalid action")
        if not isinstance(action, dict):
            return finish("invalid action")
        if "read" in action:
            result["reads_requested"] += 1
            key = action["read"]
            if action.keys() != {"read"} or key not in CHECKS or key in seen:
                return finish("denied read")
            seen[key] = groups.get(key)
            result["reads_completed"].append(key)
            continue

        decision = action.get("decision")
        cites = action.get("cite")
        request = action.get("request")
        if (action.keys() != {"decision", "cite", "request"}
                or decision not in ("routing", "payment", "review")
                or request not in (*CHECKS, "none") or not isinstance(cites, list)
                or any(key not in ("checkout", *CHECKS) for key in cites)):
            return finish("invalid action")
        result["proposal"] = action
        valid = ("checkout" in cites and len(set(cites)) == len(cites)
                 and all(seen.get(key) for key in cites))
        if decision == "review":
            if not valid or request == "none":
                return finish("invalid referral")
        elif not valid or request != "none" or not supported(action, seen):
            result["unsupported"] = True
            return finish("unsupported diagnosis")
        result["decision"] = decision
        return finish()
