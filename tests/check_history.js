// The runner closes Chrome between the two visits to this file.
(() => {
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
  };
  const click = selector => document.querySelector(selector).click();
  const key = "checkout-simulator:decisions:v1:" + cases[0].full.trace;
  const rows = () => [...byId("decision-list").children];
  const approve = action => {
    click('input[value="' + action + '"]');
    click("#approve");
    byId("approve").dispatchEvent(new Event("click"));
  };

  if (location.hash === "#save") {
    click("#compare");
    click('input[value="restart"]');
    check(!localStorage.getItem(key), "preview saved");
    for (const action of ["restart", "route", "restart", "route", "withhold", "pending"]) {
      approve(action === "restart" ? "restart" : "route");
      if (action === "withhold") click("#withhold");
      if (action !== "pending") {
        click("#verify");
        click("#new-simulation");
        check(byId("approve").disabled && byId("verify").hidden, "approval reused");
      }
    }
    const items = JSON.parse(localStorage.getItem(key)).decisions;
    check(items.length === 5 && items[0].check === null && items[4].action === "route",
          "bounded history with one entry per approval");
    check(new Set(items.map(item => item.id)).size === 5, "duplicate approval");
    check(items.slice(1).every(item => item.check && !("verified" in item.check)), "stored observations");
  } else if (location.hash === "#read") {
    const raw = localStorage.getItem(key);
    const saved = JSON.parse(raw);
    check(rows().length === 5 && byId("simulation-status").hidden, "missing or active history on restart");
    click("#decisions summary");
    const statuses = ["Recovery unverified", "Incident still open", "Recovery verified",
                      "Incident still open", "Recovery verified"];
    for (const [i, row] of rows().entries()) {
      row.click();
      check(!byId("saved-at").hidden && byId("recovery-title").textContent === statuses[i], "reassessed outcome");
      check(byId("approve").hidden && byId("verify").hidden, "history must be read-only");
      byId("verify").dispatchEvent(new Event("click"));
      const prior = saved.decisions[i].check;
      if (prior) {
        const expected = { request: prior.request, ...prior.evidence };
        check(byId("check-data").textContent === JSON.stringify(expected, null, 2), "different records on restart");
      } else {
        check(byId("result").hidden, "unverified approval gained a check");
      }
      click("#cancel-change");
    }
    check(localStorage.getItem(key) === raw, "reopening changed storage");
    click("#limited");
    check(byId("history-panel").hidden && !rows().length, "history visible in partial view");
    click("#full");
    click('[data-case="2"]');
    check(!rows().length, "cross-request history");
    click('[data-case="0"]');

    const valid = saved.decisions[2];
    function load(value) {
      localStorage.setItem(key, value);
      click("#full");
      check(!byId("history-warning").hidden && !rows().length, "invalid history accepted");
      check(localStorage.getItem(key) === value, "history changed during validation");
    }
    load("{");
    load(JSON.stringify({ source: "old", decisions: [valid] }));
    load(JSON.stringify({ source: saved.source, decisions: [valid, valid] }));
    const reused = structuredClone(valid);
    reused.id = reused.check.decision = saved.decisions[0].id;
    load(JSON.stringify({ source: saved.source, decisions: [valid, reused] }));
    const mixed = JSON.stringify({ source: saved.source, decisions: [null, valid] });
    localStorage.setItem(key, mixed);
    click("#full");
    check(rows().length === 1 && !byId("history-warning").hidden, "valid sibling lost");
    for (const change of [
      entry => entry.action = "restart",
      entry => entry.action = "retry",
      entry => entry.check.decision = saved.decisions[0].id,
      entry => entry.check.verified = true,
      entry => entry.check.withheld = true,
      entry => delete entry.check.evidence.call,
      entry => entry.check.evidence.payments[0].parent = "unrelated",
      entry => entry.check.evidence.payments[0].charged = true,
      entry => entry.check.evidence.payments = [],
    ]) {
      const bad = structuredClone(valid);
      change(bad);
      load(JSON.stringify({ source: saved.source, decisions: [bad] }));
    }
    localStorage.setItem(key, raw);
    click("#full");
    rows()[0].click();
    click("#new-simulation");
    approve("route");
    localStorage.setItem(key, raw);
    click("#verify");
    check(!byId("history-warning").hidden && localStorage.getItem(key) === raw, "overwrote a concurrent edit");
  } else {
    click("#compare");
    approve("route");
    click("#verify");
    check(!byId("history-warning").hidden && byId("boundary").textContent.includes("this tab"), "storage warning");
    click("#cancel-change");
    click("#decisions summary");
    rows()[0].click();
    check(byId("recovery-title").textContent === "Recovery verified", "in-memory fallback");
  }
  document.title = "Replay checks passed";
})();
