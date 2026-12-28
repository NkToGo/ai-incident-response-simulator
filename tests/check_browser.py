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
  get("#limited").click();
  get('[data-case="1"]').click();
  check(get("#finding").textContent === "Review required", "alert only");
  check(!document.body.innerText.includes("Invalid token"), "hidden evidence");
  get("#full").click();
  check(get("#finding").textContent === "Check payment handling", "payment");
  get("#charge-edge").click();
  get("#row-call").dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowDown"}));
  check(document.activeElement.id === "row-server", "keyboard navigation");
  get("#json").click();
  check(JSON.parse(get("#raw").innerText).service === "payment", "server evidence");
  get('[data-case="2"]').click();
  get("#row-metric").click();
  check(get("#related").hidden, "unlinked aggregate");
  get('[data-case="0"]').click();
  check(get("#payment").disabled && get("#finding").textContent === "Check routing", "routing");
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
        result = subprocess.run(
            [browser, "--headless", "--disable-gpu", "--no-first-run", "--disable-background-networking",
             f"--user-data-dir={root / 'profile'}", "--dump-dom", test.as_uri()],
            stdout=subprocess.PIPE, timeout=40, check=True,
        )
        if b"<title>Replay checks passed</title>" not in result.stdout:
            sys.exit("Replay checks failed. Inspect the browser error above.")
        print("Browser replay checks passed.")


if __name__ == "__main__":
    check_browser(sys.argv[1])
