"""Exercise the built replay in a temporary headless Chrome profile."""

from pathlib import Path
import subprocess
import sys
import tempfile


CHECKS = """
<script>
(() => {
  const get = selector => document.querySelector(selector);
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
  };
  function checkObservations(request, evidence) {
    const healthy = cases[2].full;
    const other = checkRecovery(request.target, request.target, false);
    check(other.request.trace !== request.trace && !assessRecovery(request, other.evidence).verified,
          "a different successful checkout cannot verify this request");
    check(!assessRecovery(request, healthy.records).verified, "recorded control");
    for (const [name, change] of [
      ["conflicting observation", e => e.error = "failed"],
      ["missing receipt", e => delete e.receipt],
      ["mixed receipt", e => e.receipt.trace = healthy.trace],
      ["failed checkout", e => e.receipt.grpc = 13],
      ["missing order", e => delete e.receipt.order],
      ["wrong item count", e => e.receipt.items = 2],
      ["missing call", e => delete e.call],
      ["mixed call", e => e.call.trace = other.request.trace],
      ["different target", e => e.call.target = dial.data.target],
      ["different call", e => e.call.span = other.request.span],
      ["failed call", e => e.call.grpc = 14],
      ["failed lookup and success", e => e.call.lookup_failed = "payment"],
      ["missing observations", e => delete e.payments],
      ["duplicate payment", e => e.payments.push(e.payments[0])],
      ["mixed payment", e => e.payments[0].trace = healthy.trace],
      ["wrong parent", e => e.payments[0].parent = span],
      ["wrong service", e => e.payments[0].service = "checkout"],
      ["wrong operation", e => e.payments[0].operation = "Refund"],
      ["failed payment", e => e.payments[0].grpc = 2],
      ["missing test marker", e => delete e.payments[0].synthetic],
      ["missing charge status", e => delete e.payments[0].charged],
      ["charge reported", e => e.payments[0].charged = true],
      ["conflicting error", e => e.payments[0].error = "failed"],
    ]) {
      const copy = structuredClone(evidence);
      change(copy);
      check(!assessRecovery(request, copy).verified, name);
    }
    const failed = checkout(request, { address: request.target, charge: () => 2 });
    check(failed.call.grpc === 2 && failed.receipt.grpc === 13 && !failed.receipt.order &&
          !assessRecovery(request, { ...evidence, ...failed }).verified, "a working route is insufficient");
  }
  const original = JSON.stringify(cases);
  get("#limited").click();
  check(get("#compare").hidden, "no intervention from an alert");
  get('[data-case="1"]').click();
  check(get("#finding").textContent === "Review required", "alert only");
  check(!document.body.innerText.includes("Invalid token"), "hidden evidence");
  get("#full").click();
  check(get("#compare").hidden, "no routing changes for a handler failure");
  check(get("#finding").textContent === "Check payment handling", "payment");
  get("#charge-edge").click();
  get("#row-call").dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowDown"}));
  check(document.activeElement.id === "row-server", "keyboard navigation");
  get("#json").click();
  check(JSON.parse(get("#raw").innerText).service === "payment", "server evidence");
  get('[data-case="2"]').click();
  check(get("#compare").hidden, "no intervention on a healthy control");
  get("#row-metric").click();
  check(get("#related").hidden, "unlinked aggregate");
  get('[data-case="0"]').click();
  check(get("#payment").disabled && get("#finding").textContent === "Check routing", "routing");

  const dialog = get("#recovery");
  const approve = get("#approve");
  const verify = get("#verify");
  const open = () => get("#compare").click();
  const choose = action => get('input[value="' + action + '"]').click();
  const { call, log, dial } = cases[0].full.records;
  const mixed = structuredClone(cases[0].full);
  mixed.records.dial.data.trace = cases[1].full.trace;
  check(!routingScope(mixed), "unrelated dial target");
  delete mixed.records.dial;
  check(!routingScope(mixed), "missing dial target");
  check(!proposeChange(routingScope(cases[0].full), "retry"), "no arbitrary action");
  open();
  check(dialog.open && approve.disabled && !get("#options :checked"), "no default change");
  check(get("#scope-trace").textContent === call.data.trace &&
        get("#scope-call").textContent === call.data.span, "request and outgoing call");
  choose("restart");
  check(get("#target").textContent === dial.data.target &&
        get("#restarts").textContent === "1", "restart leaves the route unchanged");
  choose("route");
  verify.click();
  check(verify.hidden && verify.disabled && get("#result").hidden, "no check from a preview");
  check(get("#target").textContent === log.data["server.address"] &&
        get("#restarts").textContent === "0", "restore configured address");
  check(get("#simulation-status").hidden && !approve.disabled, "preview only");
  get("#cancel-change").click();
  open();
  check(approve.disabled && !get("#options :checked"), "discarded preview");
  choose("route");
  get("#limited").click();
  check(!dialog.open && approve.disabled && get("#compare").hidden, "changed evidence");
  get("#full").click();

  open();
  choose("route");
  const span = call.data.span;
  call.data.span = cases[1].full.records.call.data.span;
  approve.click();
  check(!dialog.open && get("#simulation-status").hidden, "stale proposal rejected");
  call.data.span = span;

  open();
  choose("route");
  approve.click();
  call.data.span = cases[1].full.records.call.data.span;
  verify.click();
  check(!dialog.open && get("#simulation-status").hidden, "stale approval rejected");
  call.data.span = span;
  get("#full").click();

  open();
  const route = !location.hash.startsWith("#restart");
  const withhold = location.hash.endsWith("withhold");
  choose(route ? "route" : "restart");
  approve.click();
  check(approve.hidden && approve.disabled && !get("#unverified").hidden, "still open");
  approve.click();
  check(get("#phase").textContent === "After" && get("#original-target").textContent === dial.data.target,
        "approved change and original address");
  get("#close-recovery").click();
  verify.click();
  check(get("#result").hidden, "no check from a closed dialog");
  get('[data-case="1"]').click();
  check(get("#simulation-status").hidden, "no cross-request state");
  get('[data-case="0"]').click();
  open();
  check(get("#options").hidden && !get("#simulation-status").hidden, "view applied change");
  check(get("#target").textContent === (route ? log.data["server.address"] : dial.data.target) &&
        get("#restarts").textContent === (route ? "0" : "1"), "only the approved effect");

  check(!verify.hidden && !verify.disabled && !get("#withhold").checked, "ready to check");
  if (withhold) get("#withhold").click();
  verify.click();
  const passed = route && !withhold;
  const outcome = passed ? "Recovery verified" : "Incident still open";
  check(!get("#result").hidden && get("#unverified").hidden && verify.disabled && verify.hidden,
        "one check per approval");
  check(get("#recovery-title").textContent === outcome && get("#simulation-status").textContent.includes(outcome),
        "dialog and summary agree");
  const data = get("#check-data").textContent;
  const { request, receipt, call: next, payments } = JSON.parse(data);
  check(!cases.some(item => item.full.trace === request.trace) && receipt.trace === request.trace &&
        next.trace === request.trace && request.span === next.span && next.span !== span, "fresh call");
  check(get("#before-trace").textContent === call.data.trace && get("#after-trace").textContent === request.trace &&
        get("#before-call").textContent.includes(span) && get("#after-call").textContent.includes(next.span),
        "before and after");
  check(next.target === get("#target").textContent && next.grpc === (route ? 0 : 14) &&
        receipt.grpc === (route ? 0 : 13), "exercise the approved target");
  if (route) {
    check(receipt.order && receipt.items === 1 && !next.lookup_failed, "one-item order");
  } else {
    check(next.lookup_failed === call.data.lookup_failed && !receipt.order, "lookup still fails");
  }
  if (passed) {
    checkObservations(request, { receipt, call: next, payments });
    check(payments.length === 1 && payments[0].trace === request.trace && payments[0].parent === next.span &&
          payments[0].service === "payment" && payments[0].grpc === 0 && payments[0].charged === false &&
          get("#after-payment").textContent.includes(next.span), "linked payment observation");
  } else {
    check(!payments.length && get("#after-payment").textContent === (route ? "Record withheld" : "No linked record"),
          "unconfirmed payment");
  }
  verify.dispatchEvent(new Event("click"));
  get("#cancel-change").click();
  get("#limited").click();
  check(get("#simulation-status").hidden && get("#compare").hidden, "no result in alert view");
  get("#full").click();
  open();
  check(get("#check-data").textContent === data && verify.hidden, "reopen without repeating the request");
  check(original === JSON.stringify(cases), "unchanged recordings");
  document.title = "Replay checks passed";
})();
</script>
"""


def check_browser(browser, include_walkthrough=False):
    page = Path("dist/checkout.html").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        test = root / "checks.html"

        def run(action, profile):
            result = subprocess.run(
                [browser, "--headless", "--disable-gpu", "--no-first-run", "--disable-background-networking",
                 f"--user-data-dir={root / profile}", "--dump-dom", test.as_uri() + "#" + action],
                stdout=subprocess.PIPE, timeout=40, check=True,
            )
            if b"<title>Replay checks passed</title>" not in result.stdout:
                sys.exit(f"Replay checks failed for {action}. Inspect the browser error above.")
            print(f"Browser replay and {action} simulation checks passed.")

        test.write_text(page.replace("</body>", CHECKS + "</body>"), encoding="utf-8")
        for action in ("route", "restart", "route-withhold", "restart-withhold"):
            run(action, action)

        for name, script in (("shop-agent", "check_agent.js"), ("timing", "check_timing.js"),
                             ("practice", "check_practice.js")):
            checks = Path(__file__).with_name(script).read_text(encoding="utf-8")
            test.write_text(page.replace("</body>", "<script>" + checks + "</script></body>"), encoding="utf-8")
            run(name, name)

        history = Path(__file__).with_name("check_history.js").read_text(encoding="utf-8")
        setup = """
        <script>
        if (location.hash === "#blocked") {
          Object.defineProperty(window, "localStorage", { get() { throw new Error("blocked"); } });
        } else if (location.hash === "#quota") {
          Storage.prototype.setItem = () => { throw new Error("quota"); };
        }
        </script>
        """
        test.write_text(page.replace("<body>", "<body>" + setup)
                        .replace("</body>", "<script>" + history + "</script></body>"), encoding="utf-8")
        run("save", "history")
        run("read", "history")
        run("blocked", "blocked")
        run("quota", "quota")

        if include_walkthrough:
            tour = Path("dist/walkthrough/index.html").read_text(encoding="utf-8")
            checks = Path(__file__).with_name("check_walkthrough.js").read_text(encoding="utf-8")
            test.write_text(tour.replace("</body>", "<script>" + checks + "</script></body>"), encoding="utf-8")
            run("walkthrough", "walkthrough")
            checks = Path(__file__).with_name("check_practice.js").read_text(encoding="utf-8")
            test.write_text(tour.replace("</body>", "<script>" + checks + "</script></body>"), encoding="utf-8")
            run("walkthrough-practice", "walkthrough-practice")


if __name__ == "__main__":
    check_browser(sys.argv[1], "--walkthrough" in sys.argv[2:])
