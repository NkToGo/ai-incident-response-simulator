"use strict";

const historyLimit = 5;

function savedDecision({ id, approvedAt, change, result }) {
  // Save the observations, never a verdict or an executable change.
  const check = result ? {
    decision: id, request: result.request, evidence: result.evidence, withheld: result.withheld,
  } : null;
  return { id, approvedAt, action: change.action, check };
}

function readDecision(entry, scope) {
  const { id, approvedAt, action, check } = entry ?? {};
  const change = proposeChange(scope, action);
  if (!matches(entry, { id, approvedAt, action, check }) || !change ||
      typeof id !== "string" || !/^run-[0-9a-f]{8}$/.test(id) ||
      !Number.isSafeInteger(approvedAt) || approvedAt <= 0 || Number.isNaN(new Date(approvedAt).getTime())) return null;

  const decision = { id, approvedAt, change };
  if (check === null) return decision;
  const { request, evidence, withheld } = check ?? {};
  if (!matches(check, { decision: id, request, evidence, withheld }) ||
      request?.target !== change.target) return null;
  const assessment = assessRecovery(request, evidence);
  if (!(assessment.verified || assessment.missingPayment || assessment.lookupFailed) ||
      withheld !== !!assessment.missingPayment ||
      (change.target !== scope.configured) !== !!assessment.lookupFailed) return null;
  return { ...decision, result: { request, evidence, withheld, ...assessment } };
}

function readHistory(saved, scope) {
  if (!matches(saved, { source: scope.source, decisions: saved?.decisions }) ||
      !Array.isArray(saved.decisions) || saved.decisions.length > historyLimit) return null;

  // Reject both copies of a repeated decision or reused test request.
  const unique = saved.decisions.filter((item, index, all) => {
    const trace = item?.check?.request?.trace;
    return !all.some((other, i) => i !== index &&
      (item?.id === other?.id || (trace && trace === other?.check?.request?.trace)));
  });
  return unique.map(entry => readDecision(entry, scope)).filter(Boolean);
}

function createHistory(scope) {
  const key = "checkout-simulator:decisions:v1:" + scope.trace;
  const history = { entries: [], warning: "", save, refresh };
  const unavailable = "Browser storage is unavailable. New decisions and checks last only in this tab.";
  let previous, temporary = false;

  function refresh() {
    if (temporary) return;
    let raw;
    try {
      raw = localStorage.getItem(key);
    } catch {
      temporary = true;
      history.warning = unavailable;
      return;
    }
    if (raw === previous) return;
    previous = raw;
    history.entries = [];
    history.warning = "";
    if (raw === null) return;
    history.warning = "Some decisions need review. Stale, invalid or repeated records were skipped.";
    try {
      const saved = JSON.parse(raw);
      const entries = readHistory(saved, scope);
      if (!entries) return;
      history.entries = entries;
      if (entries.length === saved.decisions.length) history.warning = "";
    } catch {
      // Leave unreadable history intact until the operator approves a new simulation.
    }
  }

  function save(simulation) {
    const decision = readDecision(savedDecision(simulation), scope);
    const prior = history.entries.find(entry => entry.id === simulation.id);
    const validUpdate = prior && !prior.result && prior.approvedAt === simulation.approvedAt &&
      prior.change.action === simulation.change.action;
    if (!decision || (simulation.result ? !validUpdate : prior)) {
      history.warning = "This decision could not be matched to a unique approval. Review the simulation.";
      return;
    }
    history.entries = [decision, ...history.entries.filter(entry => entry !== prior)].slice(0, historyLimit);
    if (temporary) return;
    try {
      if (localStorage.getItem(key) !== previous) {
        temporary = true;
        history.warning = "History changed elsewhere. New work stays in this tab. Reload to see saved decisions.";
        return;
      }
      const raw = JSON.stringify({ source: scope.source, decisions: history.entries.map(savedDecision) });
      localStorage.setItem(key, raw);
      previous = raw;
      history.warning = "";
    } catch {
      temporary = true;
      history.warning = unavailable;
    }
  }

  return history;
}
