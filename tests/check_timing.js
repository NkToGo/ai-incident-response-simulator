(() => {
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
  };
  const get = selector => document.querySelector(selector);
  const all = selector => [...document.querySelectorAll("#timing-view " + selector)];
  const { requests, timing } = JSON.parse(get("#agent-recordings").textContent);
  const mode = value => get('[data-mode="' + value + '"]').click();
  const result = get("#timing-result");
  const saved = JSON.stringify(localStorage);
  get("#open-agent").click();
  get('[data-stop="7"]').click();
  const lookup = get("#requests summary");
  lookup.click();
  get("#open-timing").click();
  check(get("#lookups-view").hidden && !get("#timing-view").hidden && get("#compare").hidden, "isolation");
  check(!document.body.innerText.includes(requests[0].request), "unrelated request");
  check(get("#shared-answer").textContent === "Lens Cleaning Kit", "same answer");
  check(get("#timing-modes [aria-pressed=true]").dataset.mode === "totals", "start with totals");
  check(!result.querySelector("details, .assessment, .breakdown, .axis span"), "totals only");
  check(all(".time-track strong").map(n => n.textContent).join("|") === "127.194 ms|1,090.671 ms" &&
        result.textContent.includes("963.477 ms"), "handler time and difference");

  for (const view of ["complete", "incomplete", "conflict", "complete"]) {
    mode(view);
    const rows = all("details");
    const findings = all(".assessment");
    check(rows.length === 5 && findings.length === 2, "event and finding counts");
    timing.forEach((source, i) => {
      const { spans, finding } = source.views[view];
      check(all(".time-track code")[i].textContent === source.request, "request id");
      check(findings[i].dataset.decision === finding.decision && findings[i].textContent.includes(finding.reason),
            "timing rule");
      const links = [...findings[i].querySelectorAll("button")];
      check(links.map(link => link.textContent).join() === finding.cite.join(), "citations");
      links.at(-1).click();
      check(rows[4].open && document.activeElement === rows[4].querySelector("summary"), "event 5 citation");
      rows.forEach((row, j) => {
        const event = { ...source.events[j] };
        if (spans[j]) event.span = spans[j];
        check(row.querySelectorAll("pre")[i].textContent === JSON.stringify(event, null, 2), "visible interval");
      });
    });
    const final = rows[4].querySelector("summary").textContent;
    if (view === "complete") {
      check(findings[0].dataset.decision === "no_alert" && findings[1].dataset.decision === "slow_model",
            "slow model finding");
      check(all(".axis .model").length === 6 && all(".axis .tool").length === 4, "five calls per handler");
      check(all(".breakdown td").map(td => td.textContent).join("|") ===
            "1.418|1,002.852|+1,001.434|23.948|19.689|-4.259|101.828|68.130|-33.698", "disjoint subtotals");
      check(final.includes("A 0.241") && final.includes("B 1,002.066") && final.includes("+1,001.825"),
            "final call comparison");
    } else {
      check(findings.every(box => box.dataset.decision === "review"), "no assignment");
      check(!result.querySelector(".breakdown, .axis span") &&
            !/slow model|1,?002\.066|1089358|1,?001\.825/i.test(get("#timing-view").textContent), "stale evidence");
      check(final.includes(view === "conflict" ? "Invalid" : "Missing") && final.includes("Δ —"), "unknown change");
    }
  }

  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "Home" }));
  check(document.activeElement === get(".timed-events summary"), "paired keyboard navigation");
  get("#open-lookups").click();
  check(lookup.parentElement.open && get("#agent-stops [aria-pressed=true]").dataset.stop === "7" &&
        !document.body.innerText.includes(timing[1].request), "lookup state restored");
  get("#open-timing").click();
  check(all("details")[4].open, "timing state restored");
  mode("totals");
  check(!result.querySelector("details, .assessment, .breakdown, .axis span") &&
        !get("#timing-status").textContent.includes("Slow model"), "totals restored");
  get("#open-checkout").click();
  check(!get("#compare").hidden && get("#agent-view").hidden && saved === JSON.stringify(localStorage),
        "checkout and history unchanged");
  document.title = "Replay checks passed";
})();
