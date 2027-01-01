"use strict";

const byId = id => document.getElementById(id);
const cases = JSON.parse(byId("recordings").textContent);
const buttons = [...document.querySelectorAll("[data-case]")];
const compact = matchMedia("(max-width: 940px)");
const icons = { Connection: "route", Log: "log", Response: "response", Metric: "metric" };
const statuses = { 0: "OK", 2: "Unknown", 13: "Internal", 14: "Unavailable" };
const recovery = createRecovery();
let current = 0;
let limited = false;
let view, keys, selected;

function el(tag, text, cls) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#i-" + name);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function pressed(button, active) {
  button.setAttribute("aria-pressed", String(active));
}

function service(id, key, label, tone) {
  const node = byId(id);
  node.querySelector("small").textContent = label;
  node.dataset.tone = tone;
  node.disabled = !key;
  node.onclick = key ? () => select(key, true) : null;
}

function drawMap() {
  const { call, server, handler } = view.records;
  const lookup = call?.data.lookup_failed;
  const failed = view.records.receipt?.data.grpc === 13;
  const tone = failed ? "bad" : "good";
  const state = !call ? "unknown" : lookup ? "broken" : failed ? "received" : "complete";
  document.querySelector(".map").dataset.state = state;
  service("client", call && "receipt", !call ? "Unknown" : failed ? "Error 13" : "Order returned", call ? tone : "muted");
  service("checkout", call ? "order" : "log", !call ? "Alert" : failed ? "Failed" : "Completed", !call ? "warn" : tone);
  if (server) service("payment", "server", handler.data.error ? "Error" : "No charge", tone);
  else service("payment", null, call ? "No span" : "Unknown", "muted");
  byId("order-edge").hidden = !call;
  byId("charge-edge").hidden = !call;
  byId("charge-edge").querySelector("b").hidden = !lookup;
  byId("finding-icon").replaceChildren(icon({ unknown: "help", broken: "route", received: "alert", complete: "check" }[state]));
  byId("finding").textContent = view.finding;
  byId("summary").textContent = view.summary;
}

function timelineRow(key, index) {
  const { kind, title } = view.records[key];
  const row = el("button", undefined, "row");
  row.id = "row-" + key;
  const type = icons[kind] || "span";
  const badge = el("span", type === "span" ? "Span" : kind, "badge " + type);
  badge.prepend(icon(type));
  row.append(el("span", key === "metric" ? "Σ" : String(index + 1).padStart(2, "0"), "number"),
             el("span", title, "row-title"), badge, icon("next"));
  row.onclick = () => select(key, true);
  row.onkeydown = event => {
    const target = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: keys.length - 1 }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    if (keys[target]) {
      byId("row-" + keys[target]).focus();
      select(keys[target]);
    }
  };
  return row;
}

function showCase() {
  if (byId("checkout-view").hidden) return;
  const item = cases[current];
  view = limited && item.alert ? item.alert : item.full;
  keys = Object.keys(view.records);
  buttons.forEach((button, i) => pressed(button, current === i));
  byId("modes").hidden = !item.alert;
  byId("control").hidden = !!item.alert;
  pressed(byId("limited"), limited);
  pressed(byId("full"), !limited);
  byId("trace").textContent = view.trace ? "Trace " + view.trace : "Trace withheld";
  drawMap();
  recovery.show(view);
  byId("order-note").textContent = view.trace ? "Call sequence" : "One log excerpt";
  byId("sequence").replaceChildren(...keys.filter(key => key !== "metric").map(timelineRow));
  byId("metric").hidden = !view.records.metric;
  byId("metric").replaceChildren();
  if (view.records.metric) {
    byId("metric").append(el("h4", "Supporting metric"), timelineRow("metric", keys.indexOf("metric")));
  }
  select(view.selected);
}

function showFields(data) {
  const list = byId("values");
  list.replaceChildren();
  for (const [name, value] of Object.entries(data)) {
    const entries = name === "exemplar" ? Object.entries(value).map(([k, v]) => ["exemplar." + k, v]) : [[name, value]];
    for (const [label, raw] of entries) {
      const shown = label === "grpc" ? raw + " · " + statuses[raw] : String(raw);
      list.append(el("dt", label), el("dd", shown));
    }
  }
  byId("raw").textContent = JSON.stringify(data, null, 2);
}

function linksFor(key) {
  const records = view.records;
  const source = records[key].data;
  const a = source.exemplar || source;
  const links = byId("links");
  links.replaceChildren();
  // A run-wide counter has no trace or span. Never join it to a request.
  for (const other of keys) {
    const { data, title, kind } = records[other];
    const b = data.exemplar || data;
    if (other === key || !a.trace || a.trace !== b.trace) continue;
    if (a.span !== b.span && a.span !== b.parent && a.parent !== b.span) continue;
    const link = el("button");
    link.append(icon(icons[kind] || "span"), el("span", title), icon("next"));
    link.onclick = () => {
      select(other);
      byId("evidence-title").focus();
    };
    links.append(link);
  }
  byId("related").hidden = !links.childElementCount;
}

function select(key, inspect = false) {
  selected = key;
  const index = keys.indexOf(key);
  for (const name of keys) pressed(byId("row-" + name), name === key);
  const { kind, title, note, data } = view.records[key];
  const owner = key === "receipt" ? "client" : data.service || "checkout";
  for (const node of document.querySelectorAll(".node")) node.classList.toggle("active", node.id === owner);
  byId("kind").replaceChildren(icon(icons[kind] || "span"), document.createTextNode(kind));
  byId("count").textContent = `${index + 1} / ${keys.length}`;
  byId("prev").setAttribute("aria-disabled", String(index === 0));
  byId("next").setAttribute("aria-disabled", String(index === keys.length - 1));
  byId("record-title").textContent = title;
  byId("note").textContent = note;
  showFields(data);
  linksFor(key);
  if (inspect && compact.matches) {
    byId("evidence-title").focus({preventScroll: true});
    document.querySelector(".inspector").scrollIntoView();
  }
}

function format(json) {
  pressed(byId("fields"), !json);
  pressed(byId("json"), json);
  byId("values").hidden = json;
  byId("raw").hidden = !json;
}

buttons.forEach((button, i) => {
  button.onclick = () => { current = i; showCase(); };
});
byId("limited").onclick = () => { limited = true; showCase(); };
byId("full").onclick = () => { limited = false; showCase(); };
byId("order-edge").onclick = () => select("order", true);
byId("charge-edge").onclick = () => select("call", true);
byId("fields").onclick = () => format(false);
byId("json").onclick = () => format(true);
for (const [name, delta] of [["prev", -1], ["next", 1]]) {
  byId(name).onclick = () => {
    const key = keys[keys.indexOf(selected) + delta];
    if (key) select(key);
  };
}
byId("back").onclick = () => byId("row-" + selected).focus();
byId("help").onclick = () => byId("guide").showModal();
byId("dismiss").onclick = () => byId("guide").close();
format(false);
showCase();
