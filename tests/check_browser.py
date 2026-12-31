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
  const route = location.hash === "#route";
  choose(route ? "route" : "restart");
  approve.click();
  check(approve.hidden && approve.disabled && !get("#unverified").hidden, "still open");
  approve.click();
  check(get("#phase").textContent === "After" && get("#original-target").textContent === dial.data.target,
        "approved change and original address");
  get("#close-recovery").click();
  get('[data-case="1"]').click();
  check(get("#simulation-status").hidden, "no cross-request state");
  get('[data-case="0"]').click();
  open();
  check(get("#options").hidden && !get("#simulation-status").hidden, "view applied change");
  check(get("#target").textContent === (route ? log.data["server.address"] : dial.data.target) &&
        get("#restarts").textContent === (route ? "0" : "1"), "only the approved effect");
  check(original === JSON.stringify(cases), "unchanged recordings");
  document.title = "Replay checks passed";
})();
</script>
"""


def check_browser(browser):
    page = Path("dist/checkout.html").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        test = root / "checks.html"
        test.write_text(page.replace("</body>", CHECKS + "</body>"), encoding="utf-8")
        for action in ("route", "restart"):
            result = subprocess.run(
                [browser, "--headless", "--disable-gpu", "--no-first-run", "--disable-background-networking",
                 f"--user-data-dir={root / action}", "--dump-dom", test.as_uri() + "#" + action],
                stdout=subprocess.PIPE, timeout=40, check=True,
            )
            if b"<title>Replay checks passed</title>" not in result.stdout:
                sys.exit(f"Replay checks failed for {action}. Inspect the browser error above.")
            print(f"Browser replay and {action} simulation checks passed.")


if __name__ == "__main__":
    check_browser(sys.argv[1])
