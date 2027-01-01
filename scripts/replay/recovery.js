"use strict";

// The builder validates the recording. Only offer changes when the visible
// evidence links the failed lookup, selected address and log to one order.
function routingScope(view) {
  const { trace, records } = view;
  const order = records.order?.data;
  const call = records.call?.data;
  const dial = records.dial?.data;
  const log = records.log?.data;
  const receipt = records.receipt?.data;
  if (!trace || !order || !call || !dial || !log || records.server ||
      receipt?.trace !== trace || receipt.span !== order.parent || receipt.grpc !== 13 ||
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

function showResult(view, result) {
  const { request, evidence, verified, reason, withheld } = result;
  const { receipt, call, payments } = evidence;
  const code = record => statuses[record?.grpc] ? `${statuses[record.grpc]} (${record.grpc})` : "Unknown";
  const charge = record => record?.lookup_failed ? "Lookup failed · " + code(record) : code(record);
  byId("reason").textContent = reason;
  byId("result").classList.toggle("verified", verified);
  byId("before-trace").textContent = view.trace;
  byId("after-trace").textContent = request.trace;
  byId("before-order").textContent = code(view.records.receipt.data);
  byId("after-order").textContent = receipt?.grpc === 0 && receipt.order && receipt.items === 1
    ? "Order returned · 1 item" : code(receipt);
  byId("before-call").textContent = charge(view.records.call.data);
  byId("after-call").textContent = charge(call);
  byId("before-call").append(el("code", "Span " + view.records.call.data.span));
  if (call?.span) byId("after-call").append(el("code", "Span " + call.span));
  byId("after-payment").textContent = withheld ? "Record withheld" :
    !payments?.length ? "No linked record" : verified ? "Handled · No charge" : "Review required";
  if (payments?.length === 1 && payments[0]?.parent) {
    byId("after-payment").append(el("code", "Parent " + payments[0].parent));
  }
  byId("check-details").open = false;
  byId("check-data").textContent = JSON.stringify({ request, ...evidence }, null, 2);
}

function outcome(result) {
  if (!result) return "Recovery unverified";
  return result.verified ? "Recovery verified" : "Incident still open";
}

function createRecovery() {
  const dialog = byId("recovery");
  const launch = byId("compare");
  const choices = byId("options");
  const approve = byId("approve");
  const verify = byId("verify");
  const withhold = byId("withhold");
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
    const { change, result } = simulations.get(active) ?? {};
    title.textContent = change ? outcome(result) : "Compare changes";
    dialog.setAttribute("aria-describedby", result ? "reason" : "scope");
    byId("scope").hidden = byId("cause").hidden = !!result;
    byId("scope-trace").textContent = scope.trace;
    byId("scope-call").textContent = scope.call;
    byId("cause").textContent = `Checkout could not resolve the host in ${scope.target}. The log lists ${scope.configured}.`;
    byId("original-target").textContent = scope.target;
    byId("phase").textContent = change ? "After" : "Proposed";
    byId("applied").textContent = change ? change.title + " · Applied in simulation" : "";
    byId("applied").hidden = !change;
    byId("unverified").hidden = verify.hidden = verify.disabled = !change || !!result;
    withhold.checked = false;
    byId("result").hidden = !result;
    if (result) showResult(active, result);
    choices.hidden = approve.hidden = !!change;
    byId("cancel-change").textContent = change ? "Close" : "Leave open";
    byId("boundary").textContent = change
      ? "The recording is unchanged. Reload the page to try another option."
      : "Simulation only. No order retry or real payment.";
    preview(change);
  }

  function updateStatus() {
    const simulation = simulations.get(active);
    const result = simulation?.result;
    launch.querySelector("span").textContent = result ? "View check" : simulation ? "View change" : "Compare changes";
    status.hidden = !simulation;
    status.classList.toggle("verified", !!result?.verified);
    status.textContent = simulation ? "Simulation · " + outcome(result) : "";
  }

  function matchesScope(expected) {
    const current = routingScope(active);
    return current && Object.keys(expected).every(key => current[key] === expected[key]);
  }

  function show(view) {
    dialog.close();
    clearChoice();
    active = view;
    scope = routingScope(view);
    const simulation = simulations.get(active);
    if (simulation && !matchesScope(simulation.scope)) simulations.delete(active);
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
    if (!matchesScope(scope) || choices.querySelector(":checked")?.value !== pending.action) {
      show(active);
      return;
    }
    simulations.set(active, { scope, change: pending });
    clearChoice();
    updateStatus();
    display();
    title.focus();
  };
  verify.onclick = () => {
    const simulation = simulations.get(active);
    if (!dialog.open || !simulation || simulation.result) return;
    if (!matchesScope(simulation.scope)) {
      show(active);
      return;
    }
    simulation.result = checkRecovery(simulation.change.target, scope.configured, withhold.checked);
    updateStatus();
    display();
    title.focus();
  };
  byId("cancel-change").onclick = byId("close-recovery").onclick = () => dialog.close();
  dialog.onclose = () => { if (!dialog.open) clearChoice(); };
  return { show };
}
