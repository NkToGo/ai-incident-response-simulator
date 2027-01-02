"use strict";

function eventLink(details, number, letter, label) {
  const button = el("button", label ?? number);
  if (!label) button.setAttribute("aria-label", "Inspect event " + number + " in request " + letter);
  button.onclick = () => {
    const target = details[number - 1];
    target.open = true;
    target.querySelector("summary").focus();
    target.scrollIntoView({ block: "nearest" });
  };
  return button;
}

function navigateEvents(summary, details, index) {
  summary.onkeydown = event => {
    const next = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: details.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    details[next]?.querySelector("summary").focus();
  };
}

function assessment(finding, details, letter, symbol, description) {
  const box = el("div", undefined, "assessment");
  box.dataset.decision = finding.decision;
  const verdict = el("h3", description);
  verdict.prepend(icon(symbol));
  const explanation = el("p", [finding.reason, finding.follow_up].filter(Boolean).join(" "));
  const citations = el("div", undefined, "citations");
  citations.append("Evidence", ...finding.cite.map(n => eventLink(details, n, letter)));
  box.append(verdict, explanation, citations);
  return box;
}

function createAgentReplay({ names, requests, timing }) {
  const stops = [...byId("agent-stops").querySelectorAll("button")];
  const outcomes = {
    review: ["help", "Return unconfirmed"],
    no_alert: ["check", "No repetition alert"],
    repeated_lookups: ["alert", "Repeated lookups"],
  };

  function answerTable(events, first) {
    const table = el("table", undefined, "answer-check");
    const returns = [...first.values()];
    const lists = returns.map(n => events[n - 1].items);
    const header = el("tr");
    header.append(el("th", "Suggestion"), ...returns.map(n => el("th", "Event " + n)));
    table.append(el("caption", "Check the answer"), header);
    for (const id of new Set(lists.flat())) {
      const row = el("tr");
      row.append(el("th", names[id]), ...lists.map(items => el("td", items.includes(id) ? "Yes" : "No")));
      row.classList.toggle("shared", lists.every(items => items.includes(id)));
      table.append(row);
    }
    return table;
  }

  function requestPanel(record, letter, stop) {
    const events = record.events.slice(0, stop);
    const finding = record.findings[events.length];
    const panel = el("section", undefined, "panel request");
    const heading = el("div", undefined, "heading");
    const title = el("h2", "Request " + letter);
    title.id = "request-" + letter;
    panel.setAttribute("aria-labelledby", title.id);
    heading.append(title, el("code", record.request));
    const counts = el("div", undefined, "totals");
    for (const kind of ["requested", "completed"]) {
      const total = el("span", " " + kind);
      total.prepend(el("b", events.filter(event => event.event === kind).length));
      counts.append(total);
    }
    heading.append(counts);
    const sequence = el("div", undefined, "events");
    const details = [];

    function jump(number, label) {
      return eventLink(details, number, letter, label);
    }

    // Call identifiers and earlier results are meaningful only inside this request.
    const calls = new Map();
    const first = new Map();
    const products = ids => ids.map(id => names[id]).join(" · ");
    events.forEach((event, index) => {
      const number = index + 1;
      const item = el("details");
      const summary = el("summary");
      const body = el("div", undefined, "event-body");
      const kind = event.event;
      const label = el("span", kind, "event-kind");
      const text = el("span", undefined, "event-text");
      item.dataset.event = kind;
      if (kind === "requested") {
        calls.set(event.call, { number, product: event.product, body });
        text.textContent = names[event.product];
        if (index + 1 === events.length) body.append(el("p", "No return is visible for this call yet."));
      } else if (kind === "completed") {
        const call = calls.get(event.call);
        text.textContent = products(event.items);
        call.body.append(jump(number, "Return · Event " + number));
        body.append(jump(call.number, "Requested " + names[call.product] + " · Event " + call.number));
        const earlier = first.get(call.product);
        if (!earlier) first.set(call.product, number);
        else if (JSON.stringify(event.items) === JSON.stringify(events[earlier - 1].items)) {
          text.append(el("small", "Same items as event " + earlier));
          body.append(jump(earlier, "Compare with event " + earlier));
        }
      } else if (kind === "answered") {
        text.textContent = products(event.shared);
      } else {
        text.textContent = "Handler error " + event.status + " · No answer";
        if (finding.decision === "repeated_lookups") {
          body.append(el("p", "Every lookup returned successfully. Check the agent's stopping condition before treating these calls as retries after a tool failure."));
        }
      }
      summary.append(el("span", number, "number"), label, text, icon("next"));
      navigateEvents(summary, details, index);
      body.prepend(el("pre", JSON.stringify(event, null, 2)));
      item.append(summary, body);
      sequence.append(item);
      details.push(item);
    });

    if (stop === undefined && events.at(-1).event === "answered") {
      sequence.append(answerTable(events, first));
    }
    panel.append(heading, assessment(finding, details, letter, ...outcomes[finding.decision]), sequence);
    return panel;
  }

  function show(stop) {
    for (const button of stops) pressed(button, button.dataset.stop === stop);
    const end = stop === "all" ? undefined : Number(stop);
    byId("requests").replaceChildren(...requests.map((record, i) => requestPanel(record, "AB"[i], end)));
    byId("agent-status").textContent = [...byId("requests").children].map(panel =>
      [panel.querySelector("h2"), panel.querySelector("h3"), ...panel.querySelectorAll(".totals span")]
        .map(node => node.textContent).join(", ")).join(". ");
  }

  byId("products").textContent = requests[0].products.map(id => names[id]).join(" + ");
  for (const button of stops) button.onclick = () => show(button.dataset.stop);
  show("3");
  createTimingReplay(timing, names);
  function chooseTiming(active) {
    byId("lookups-view").hidden = active;
    byId("timing-view").hidden = !active;
    pressed(byId("open-lookups"), !active);
    pressed(byId("open-timing"), active);
  }
  byId("open-lookups").onclick = () => chooseTiming(false);
  byId("open-timing").onclick = () => chooseTiming(true);
}

function switchInvestigation(button) {
  if (button.getAttribute("aria-pressed") === "true") return;
  const active = button.getAttribute("aria-controls");
  for (const area of ["checkout", "agent", "practice"]) {
    byId(area + "-view").hidden = byId(area + "-guide").hidden = active !== area + "-view";
  }
  for (const option of document.querySelectorAll("#areas button")) pressed(option, option === button);
  document.title = button.textContent.trim() + " · AI Incident Response Simulator";
  recovery.show(active === "checkout-view" ? view : null);
  if (button.dataset.incident) practice(button.dataset.incident);
}

const shop = JSON.parse(byId("agent-recordings").textContent);
const practice = createPractice(shop);
createAgentReplay(shop);
for (const option of document.querySelectorAll("#areas button")) {
  option.onclick = () => switchInvestigation(option);
}
