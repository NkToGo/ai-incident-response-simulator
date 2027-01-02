"use strict";

function startWalkthrough() {
  const byId = id => document.getElementById(id);
  const write = (id, value) => { byId(id).textContent = value; };
  const { view, proposal } = JSON.parse(byId("evidence").textContent);
  const scope = routingScope(view);
  const practice = createPractice(JSON.parse(byId("agent-recordings").textContent));
  const options = [...document.querySelectorAll('input[name="change"]')];
  let phase, pending, approved;

  function inScope() {
    if (scope && routingScope(view)?.source === scope.source) return true;
    phase = null;
    byId("tour").hidden = true;
    byId("unavailable").hidden = false;
    return false;
  }

  function display(next, step, title, context) {
    const initial = phase === undefined;
    phase = next;
    for (const task of document.querySelectorAll(".task")) task.hidden = task.id !== next;
    document.querySelectorAll("#tour ol li").forEach((item, index) => {
      item.classList.toggle("done", index < step - 1);
      if (index === step - 1) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    write("title", title);
    write("context", context);
    byId("raw").open = byId("about").open = false;
    if (!initial) {
      byId("title").focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }

  function fields(id, values) {
    const list = byId(id);
    list.replaceChildren();
    for (const [label, value] of values) {
      const term = document.createElement("dt");
      const data = document.createElement("dd");
      term.textContent = label;
      data.textContent = value;
      list.append(term, data);
    }
  }

  function path(state, note, origin) {
    byId("charge-edge").textContent = { unknown: "?", failed: "×", passed: "✓" }[state];
    byId("charge-edge").dataset.state = state;
    write("path-note", note);
    write("origin", origin);
  }

  function clearChoice() {
    pending = approved = null;
    for (const input of options) input.checked = false;
    byId("withhold").checked = false;
    byId("approve").disabled = byId("verify").disabled = true;
    write("preview", "");
  }

  function reset() {
    if (!inScope()) return;
    clearChoice();
    byId("tour").hidden = false;
    display("alert", 1, "A checkout just failed", "A shopper tried to buy a telescope. You’re on call for the shop.");
    path("unknown", "Checkout reported a failed charge.", "Recorded alert");
    write("source", "Checkout log");
    const log = view.records.log.data;
    fields("fields", [["Message", log.event], ["Server address", log["server.address"]]]);
    byId("raw").hidden = true;
    write("records", "");
  }

  function reveal(feedback) {
    clearChoice();
    display("decision", 2, "Follow the failed call", "Compare the address in the alert with the one checkout actually tried.");
    path("failed", "The address lookup failed before payment.", "Recorded call");
    write("source", "Charge call");
    fields("fields", [
      ["Configured", scope.configured], ["Tried", scope.target],
      ["Lookup failed", view.records.call.data.lookup_failed],
    ]);
    const records = Object.fromEntries(Object.entries(view.records).map(([key, row]) => [key, row.data]));
    write("records", JSON.stringify(records, null, 2));
    byId("raw").hidden = false;
    write("feedback", feedback);
    const labels = { checkout: "checkout", dial: "the destination" };
    write("advice", "The model suggested checking " + proposal.decision + ". It cited " +
      proposal.cite.map(key => labels[key]).join(" and ") +
      " but left out the failed call. The simulator sent the proposal for review.");
  }

  const feedback = {
    yes: "The alert names payment, but that address comes from configuration. Checkout tried another host.",
    no: "The call did fail before payment. Only the lookup record confirms it. The alert alone couldn’t tell us.",
    unknown: "Right. The alert gives the configured address. The call shows that checkout tried another host.",
  };
  for (const button of document.querySelectorAll("[data-answer]")) {
    button.onclick = () => {
      if (phase === "alert" && inScope()) reveal(feedback[button.dataset.answer]);
    };
  }

  for (const input of options) {
    input.onchange = () => {
      if (phase !== "decision" || !input.checked || !inScope()) return;
      pending = proposeChange(scope, input.value);
      byId("approve").disabled = !pending;
      if (!pending) return;
      write("preview", pending.action === "route"
        ? "Checkout will use " + pending.target + " for the next order."
        : "Payment will restart once. Checkout will still try " + pending.target + ".");
    };
  }

  byId("approve").onclick = () => {
    if (phase !== "decision" || !pending || !inScope() ||
        options.find(input => input.checked)?.value !== pending.action) return;
    approved = pending;
    pending = null;
    byId("approve").disabled = true;
    display("test", 3, "Check recovery", "The simulated change is in place. The incident is still open.");
    write("applied", approved.restarts ? "Payment restarted in this tab." : "Route restored in this tab.");
    byId("verify").disabled = false;
  };

  function finish(verified, reason, lesson) {
    display("outcome", approved ? 3 : 2, verified ? "Recovery verified" : "Incident still open",
      approved ? approved.title + " · Simulated recovery check" : "You left the recorded order unchanged.");
    write("verdict", verified ? "Why it worked" : "Keep investigating");
    write("reason", reason);
    write("lesson", lesson);
    byId("comparison").hidden = !approved;
    if (approved) fields("targets", [["Recorded", scope.target], ["Simulated", approved.target]]);
    else byId("targets").replaceChildren();
  }

  byId("defer").onclick = () => {
    if (phase !== "decision" || !inScope()) return;
    clearChoice();
    finish(false, "No change was applied and no test order ran.",
      "Ask the checkout team why the selected address differs from the configured payment address.");
  };

  byId("verify").onclick = () => {
    if (phase !== "test" || !approved || !inScope()) return;
    byId("verify").disabled = true;
    const result = checkRecovery(approved.target, scope.configured, byId("withhold").checked);
    const { request, evidence, verified, lookupFailed, withheld } = result;
    const payment = verified ? "Handled · No charge" : withheld ? "Record withheld" : "Unconfirmed";
    path(verified ? "passed" : lookupFailed ? "failed" : "unknown", result.reason, "New test order");
    write("source", "Simulated records");
    fields("fields", [
      ["Order", evidence.receipt.grpc === 0 ? "Returned · 1 item" : "Failed"],
      ["Charge call", lookupFailed ? "Lookup failed" : evidence.call.grpc === 0 ? "Succeeded" : "Unconfirmed"],
      ["Payment", payment],
    ]);
    write("records", JSON.stringify({ request, ...evidence }, null, 2));
    finish(verified, verified ? "Restoring the route let checkout reach payment. Both services recorded the same successful call."
      : lookupFailed ? "Restarting payment left the failing destination in place."
      : "The evidence does not confirm that payment handled this order.",
      verified ? "Open the records. The outgoing call’s span and the payment record’s parent both read " + request.span + "."
        : lookupFailed ? "Try restoring the route and check a new order."
        : "Check the payment record for the same request before closing the incident.");
  };

  byId("retry").onclick = () => {
    if (phase === "outcome" && inScope()) reveal("Start again from the recorded failure. Each change needs a new approval.");
  };
  const incidents = [...document.querySelectorAll("[data-incident]")];
  let current = "checkout";
  function choose(incident) {
    current = incident;
    for (const button of incidents) {
      button.setAttribute("aria-pressed", button.dataset.incident === current);
    }
    byId("practice").hidden = current === "checkout";
    if (current === "checkout") return reset();
    phase = null;
    clearChoice();
    byId("tour").hidden = byId("unavailable").hidden = true;
    practice(current);
  }
  for (const button of incidents) {
    button.onclick = () => {
      if (current !== button.dataset.incident) choose(button.dataset.incident);
    };
  }
  byId("next-incident").onclick = () => choose("loop");
  byId("reset").onclick = () => choose(current);
  reset();
}

startWalkthrough();
