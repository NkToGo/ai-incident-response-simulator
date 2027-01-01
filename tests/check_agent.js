(() => {
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
  };
  const get = selector => document.querySelector(selector);
  const sources = JSON.parse(get("#agent-recordings").textContent).requests;
  const checkout = JSON.stringify(cases);
  const panels = () => [...document.querySelectorAll(".request")];
  const stop = n => get('[data-stop="' + n + '"]').click();
  const events = panel => [...panel.querySelectorAll(".events details")];

  get("#compare").click();
  get('input[value="restart"]').click();
  get("#approve").click();
  get("#cancel-change").click();
  const saved = JSON.stringify(localStorage);
  get("#open-agent").click();
  check(get("#checkout-view").hidden && !get("#agent-view").hidden && get("#compare").hidden, "agent isolation");
  get("#compare").click();
  check(!get("#recovery").open && !document.body.innerText.includes(cases[0].full.trace), "checkout leaked");
  check(get('[data-stop="3"]').getAttribute("aria-pressed") === "true", "start at event 3");

  for (const limit of [3, 5, 7, "all"]) {
    stop(limit);
    for (const [i, panel] of panels().entries()) {
      const source = sources[i];
      const visible = source.events.slice(0, limit === "all" ? undefined : limit);
      const rows = events(panel);
      check(rows.length === visible.length && panel.querySelector("code").textContent === source.request,
            "request and event count");
      for (const [n, row] of rows.entries()) {
        check(row.querySelector("pre").textContent === JSON.stringify(visible[n], null, 2), "source event");
        check(row.dataset.event === visible[n].event, "requested versus completed");
      }
      const totals = [...panel.querySelectorAll(".totals b")].map(node => Number(node.textContent));
      for (const [index, kind] of ["requested", "completed"].entries()) {
        check(totals[index] === visible.filter(e => e.event === kind).length, kind + " total");
      }
      const finding = source.findings[visible.length];
      check(panel.querySelector(".assessment").dataset.decision === finding.decision, "wrong assessment");
      const links = [...panel.querySelectorAll(".citations button")];
      check(links.map(link => link.textContent).join() === finding.cite.join(), "citations");
      links[0].click();
      check(rows[finding.cite[0] - 1].open && panel.contains(document.activeElement), "citation target");
      check(!panel.textContent.includes(sources[1 - i].request), "unrelated request");
    }
    const [a, b] = panels();
    if (limit === 5 || limit === 7) {
      check(events(a)[4].dataset.event === "answered" && events(b).at(-1).dataset.event === "requested",
            "different paths");
      check(!events(b).at(-1).querySelector("button") && b.querySelector(".assessment").dataset.decision === "review",
            "pending call has no return link");
    }
  }

  const [a, b] = panels();
  check(a.querySelector(".shared th").textContent === "Lens Cleaning Kit", "shared item");
  check(b.querySelector(".assessment").dataset.decision === "repeated_lookups" &&
        b.textContent.includes("Handler error 500"), "repeated work and handler outcome");
  const rows = events(b);
  rows[5].querySelector("summary").click();
  rows[5].querySelector("button").click();
  check(rows[4].open && rows[4].contains(document.activeElement), "matching request");
  rows[4].querySelector("button").click();
  check(rows[5].contains(document.activeElement), "matching return");
  rows[5].querySelector("button:last-child").click();
  check(rows[1].contains(document.activeElement), "unchanged earlier result");
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowDown"}));
  check(rows[2].contains(document.activeElement), "navigate in this request");

  stop(3);
  check(!get("#agent-view").textContent.includes("500") && !get("#agent-view").textContent.includes("Answered") &&
        !get("#agent-view").textContent.includes(sources[1].events[4].call) &&
        !get(".answer-check") && !get(".events [open]"), "later events leaked");
  get("#open-checkout").click();
  check(get("#agent-view").hidden && !get("#checkout-view").hidden && !get("#compare").hidden,
        "checkout restored");
  get("#compare").click();
  check(get("#restarts").textContent === "1" && !get("#verify").hidden &&
        saved === JSON.stringify(localStorage) && checkout === JSON.stringify(cases), "unchanged checkout");
  document.title = "Replay checks passed";
})();
