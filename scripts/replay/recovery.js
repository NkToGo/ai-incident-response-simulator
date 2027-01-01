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

  const source = JSON.stringify(Object.values(records).map(record => record.data));
  return { trace, call: call.span, target: dial.target, configured: log["server.address"], source };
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

function showHistory(history, open) {
  const { entries, warning } = history ?? { entries: [], warning: "" };
  byId("history-panel").hidden = !entries.length && !warning;
  byId("history-warning").hidden = !warning;
  byId("history-warning").textContent = warning;
  byId("decisions").hidden = !entries.length;
  byId("decision-count").textContent = entries.length;
  byId("decision-list").replaceChildren(...entries.map(entry => {
    const row = el("button");
    row.setAttribute("aria-haspopup", "dialog");
    const description = el("span", entry.change.title);
    const reference = entry.result?.request.trace ?? entry.id;
    description.append(el("small", new Date(entry.approvedAt).toLocaleString() + " · " + reference));
    row.append(description, el("span", outcome(entry.result), entry.result?.verified ? "verified" : "open"), icon("next"));
    row.onclick = () => open(entry);
    return row;
  }));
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
  // A saved decision can be inspected but never becomes the active simulation.
  const sessions = new WeakMap();
  let active, session, pending, archived;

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
    const { scope, history, simulation } = session;
    const { change, result } = archived ?? simulation ?? {};
    title.textContent = change ? outcome(result) : "Compare changes";
    byId("saved-at").hidden = !archived;
    byId("saved-at").textContent = archived
      ? "Read-only · Approved " + new Date(archived.approvedAt).toLocaleString() : "";
    dialog.setAttribute("aria-describedby", result ? "reason" : "scope");
    byId("scope").hidden = byId("cause").hidden = !!result;
    byId("scope-trace").textContent = scope.trace;
    byId("scope-call").textContent = scope.call;
    byId("cause").textContent = `Checkout could not resolve the host in ${scope.target}. The log lists ${scope.configured}.`;
    byId("original-target").textContent = scope.target;
    byId("phase").textContent = change ? "After" : "Proposed";
    byId("applied").textContent = change ? change.title + " · Applied in simulation" : "";
    byId("applied").hidden = !change;
    byId("unverified").hidden = verify.hidden = verify.disabled = !change || !!result || !!archived;
    withhold.checked = false;
    byId("result").hidden = !result;
    if (result) showResult(active, result);
    choices.hidden = approve.hidden = !!change;
    byId("cancel-change").textContent = change ? "Close" : "Leave open";
    byId("new-simulation").hidden = !change;
    const boundary = byId("boundary");
    if (archived) {
      boundary.textContent = result ? "These records come from the original check." : "Incident open. No recovery check was saved.";
    } else {
      boundary.textContent = history.warning || (change
        ? "Saved to decision history in this browser. The recording is unchanged."
        : "Simulation only. This browser keeps the five most recent approvals.");
    }
    preview(change);
  }

  function updateStatus() {
    const simulation = session?.simulation;
    const result = simulation?.result;
    launch.querySelector("span").textContent = result ? "View check" : simulation ? "View change" : "Compare changes";
    status.hidden = !simulation;
    status.classList.toggle("verified", !!result?.verified);
    status.textContent = simulation ? "Simulation · " + outcome(result) : "";
    showHistory(session?.history, openDialog);
  }

  function matchesScope() {
    const current = routingScope(active);
    return current && current.source === session.scope.source;
  }

  function show(view) {
    dialog.close();
    clearChoice();
    archived = null;
    active = view;
    const scope = view && routingScope(view);
    session = null;
    if (scope) {
      session = sessions.get(view);
      if (session?.scope.source !== scope.source) {
        session = { scope, history: createHistory(scope) };
        sessions.set(view, session);
      }
      session.history.refresh();
    } else if (view) {
      sessions.delete(view);
    }
    launch.hidden = !scope;
    updateStatus();
  }

  function openDialog(entry) {
    if (!session || dialog.open) return;
    if (!matchesScope()) {
      show(active);
      return;
    }
    session.history.refresh();
    if (entry && !session.history.entries.includes(entry)) {
      updateStatus();
      return;
    }
    archived = entry;
    clearChoice();
    display();
    dialog.showModal();
  }

  launch.onclick = () => openDialog();
  choices.onchange = () => {
    if (!dialog.open || archived || !session || session.simulation) return;
    pending = proposeChange(session.scope, choices.querySelector(":checked")?.value);
    approve.disabled = !pending;
    preview(pending);
  };
  approve.onclick = () => {
    if (!dialog.open || archived || !pending || session.simulation) return;
    if (!matchesScope() || choices.querySelector(":checked")?.value !== pending.action) {
      show(active);
      return;
    }
    session.simulation = { change: pending, id: simulationId("run"), approvedAt: Date.now() };
    session.history.save(session.simulation);
    clearChoice();
    updateStatus();
    display();
    title.focus();
  };
  verify.onclick = () => {
    const simulation = session?.simulation;
    if (!dialog.open || archived || !simulation || simulation.result) return;
    if (!matchesScope()) {
      show(active);
      return;
    }
    simulation.result = checkRecovery(simulation.change.target, session.scope.configured, withhold.checked);
    session.history.save(simulation);
    updateStatus();
    display();
    title.focus();
  };
  byId("new-simulation").onclick = () => {
    if (!dialog.open || (!archived && !session.simulation)) return;
    dialog.close();
    session.simulation = null;
    updateStatus();
    launch.focus();
    openDialog();
  };
  byId("cancel-change").onclick = byId("close-recovery").onclick = () => dialog.close();
  dialog.onclose = () => { if (!dialog.open) clearChoice(); };
  return { show };
}
