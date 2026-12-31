"use strict";

// The builder validates the recording. Only offer changes when the visible
// evidence links the failed lookup, selected address and log to one order.
function routingScope(view) {
  const { trace, records } = view;
  const order = records.order?.data;
  const call = records.call?.data;
  const dial = records.dial?.data;
  const log = records.log?.data;
  if (!trace || !order || !call || !dial || !log || records.server ||
      ![order, call, dial, log].every(row => row.trace === trace) ||
      call.parent !== order.span || dial.span !== order.span || log.span !== order.span ||
      call.grpc !== 14 || !call.lookup_failed || !dial.target || !log["server.address"] ||
      dial.target.split(":")[0].toLowerCase() !== call.lookup_failed.toLowerCase()) return null;

  return { trace, call: call.span, target: dial.target, configured: log["server.address"] };
}

function proposeChange(scope, action) {
  switch (action) {
    case "route":
      return { action, title: "Restore the route", target: scope.configured, restarts: 0 };
    case "restart":
      return { action, title: "Restart payment", target: scope.target, restarts: 1 };
    default:
      return null;
  }
}

function createRecovery() {
  const dialog = byId("recovery");
  const launch = byId("compare");
  const choices = byId("options");
  const approve = byId("approve");
  const title = byId("recovery-title");
  const status = byId("simulation-status");
  // One simulation per full recording. Keep applied state out of the evidence.
  const simulations = new WeakMap();
  let active, scope, pending;

  function clearChoice() {
    pending = null;
    approve.disabled = true;
    for (const input of choices.elements) input.checked = false;
  }

  function preview(change) {
    byId("target").textContent = change?.target ?? "—";
    byId("restarts").textContent = change?.restarts ?? "—";
    byId("target").classList.toggle("changed", change?.action === "route");
    byId("restarts").classList.toggle("changed", change?.action === "restart");
  }

  function display() {
    const change = simulations.get(active);
    title.textContent = change ? "Recovery unverified" : "Compare changes";
    byId("scope-trace").textContent = scope.trace;
    byId("scope-call").textContent = scope.call;
    byId("cause").textContent = `Checkout could not resolve the host in ${scope.target}. The log lists ${scope.configured}.`;
    byId("original-target").textContent = scope.target;
    byId("phase").textContent = change ? "After" : "Proposed";
    byId("applied").textContent = change ? change.title + " · Applied in simulation" : "";
    byId("applied").hidden = byId("unverified").hidden = !change;
    choices.hidden = approve.hidden = !!change;
    byId("cancel-change").textContent = change ? "Close" : "Leave open";
    byId("boundary").textContent = change
      ? "The recording is unchanged. Reload the page to try another option."
      : "Simulation only. No order retry or real payment.";
    preview(change);
  }

  function updateStatus() {
    const changed = simulations.has(active);
    launch.querySelector("span").textContent = changed ? "View change" : "Compare changes";
    status.hidden = !changed;
    status.textContent = changed ? "Simulation changed · Recovery unverified" : "";
  }

  function show(view) {
    dialog.close();
    clearChoice();
    active = view;
    scope = routingScope(view);
    launch.hidden = !scope;
    updateStatus();
  }

  launch.onclick = () => {
    if (!scope) return;
    clearChoice();
    display();
    dialog.showModal();
  };
  choices.onchange = () => {
    if (!dialog.open || !scope || simulations.has(active)) return;
    pending = proposeChange(scope, choices.querySelector(":checked")?.value);
    approve.disabled = !pending;
    preview(pending);
  };
  approve.onclick = () => {
    if (!dialog.open || !pending || simulations.has(active)) return;
    const current = routingScope(active);
    if (!current || Object.keys(scope).some(key => current[key] !== scope[key]) ||
        choices.querySelector(":checked")?.value !== pending.action) {
      clearChoice();
      dialog.close();
      return;
    }
    simulations.set(active, pending);
    clearChoice();
    updateStatus();
    display();
    title.focus();
  };
  byId("cancel-change").onclick = byId("close-recovery").onclick = () => dialog.close();
  dialog.onclose = () => { if (!dialog.open) clearChoice(); };
  return { show };
}
