"use strict";

function createTimingReplay(pair, names) {
  const modes = [...byId("timing-modes").querySelectorAll("button")];
  const totals = pair.map(record => record.elapsed_us);
  const scale = Math.max(...totals);
  const format = new Intl.NumberFormat("en-US", { minimumFractionDigits: 3, maximumFractionDigits: 3 });
  const ms = us => format.format(us / 1000);
  const change = (a, b) => (b > a ? "+" : "") + ms(b - a);
  const duration = span => span.end_us - span.start_us;
  const products = ids => ids.map(id => names[id]).join(" · ");
  const outcomes = {
    no_alert: ["check", "No timing alert"],
    slow_model: ["alert", "Slow model call"],
    slow_tool: ["alert", "Slow tool call"],
    review: ["help", "Review required"],
  };
  const notes = {
    totals: "These totals cover time inside the handler. Choose All intervals to locate the difference.",
    complete: "Gaps include setup, time between calls and time after the last call. Each part counts once.",
    incomplete: "Practice view · The last interval is missing in both requests. The totals cannot separate that call from the gaps.",
    conflict: "Practice view · Both final intervals end after the handler returned. Check the clocks before comparing the parts.",
  };

  function panel(title, note) {
    const section = el("section", undefined, "panel");
    const header = el("div", undefined, "heading");
    header.append(el("h2", title));
    if (note) header.append(el("span", note, "caption"));
    section.append(header);
    return section;
  }

  function track(record, spans, index) {
    const row = el("div", undefined, "time-track");
    row.append(el("b", "Request " + "AB"[index]), el("code", record.request),
               el("strong", ms(record.elapsed_us) + " ms"));
    const axis = el("div", undefined, "axis");
    axis.setAttribute("aria-hidden", "true");
    const bar = el("div", undefined, spans ? "gaps" : "total");
    bar.style.width = 100 * record.elapsed_us / scale + "%";
    for (const span of spans ?? []) {
      const part = el("span", undefined, span.kind);
      part.style.left = 100 * span.start_us / record.elapsed_us + "%";
      part.style.width = 100 * duration(span) / record.elapsed_us + "%";
      bar.append(part);
    }
    axis.append(bar);
    row.append(axis);
    return row;
  }

  function breakdown(views) {
    const table = el("table", undefined, "breakdown");
    const header = el("tr");
    for (const title of ["Time (ms)", "A", "B", "B − A"]) header.append(el("th", title));
    table.append(header);
    const parts = views.map(({ spans }, i) => {
      const times = { model: 0, tool: 0, gaps: totals[i] };
      for (const span of spans) {
        times[span.kind] += duration(span);
        times.gaps -= duration(span);
      }
      return times;
    });
    for (const [kind, label] of [["model", "Model calls"], ["tool", "Tool calls"], ["gaps", "Gaps"]]) {
      const [a, b] = parts.map(part => part[kind]);
      const row = el("tr");
      const name = el("th", label);
      name.prepend(el("span", undefined, kind));
      row.append(name, el("td", ms(a)), el("td", ms(b)), el("td", change(a, b)));
      table.append(row);
    }
    return table;
  }

  function eventTitle(event) {
    if (event.event === "requested") return "Model asks about " + names[event.product];
    if (event.event === "completed") return "Tool returns suggestions";
    return "Model answers the shopper";
  }

  function eventList(views) {
    const list = el("div", undefined, "events timed-events");
    const details = [];
    pair[0].events.forEach((event, index) => {
      const item = el("details");
      const summary = el("summary");
      const title = el("span", eventTitle(event));
      title.prepend(el("span", index + 1, "number"));
      const body = el("div", undefined, "event-body");
      const values = el("span", undefined, "durations");
      const times = views.map(({ spans }, i) => {
        const message = pair[i].events[index];
        const span = spans[index];
        const source = el("div");
        const label = "Request " + "AB"[i];
        const valid = span && span.end_us <= totals[i];
        const time = valid ? ms(duration(span)) : span ? "Invalid" : "Missing";
        values.append(el("span", "AB"[i] + " " + time));
        source.append(el("h3", label + " · " + time + (valid ? " ms" : "")));
        if (span) {
          source.append(el("p", ms(span.start_us) + " → " + ms(span.end_us) + " ms from handler start"));
          if (!valid) source.append(el("b", "Outside the handler total of " + ms(totals[i]) + " ms"));
        } else {
          source.append(el("p", "Start and end times unavailable."));
        }
        if (message.items) source.append(el("p", products(message.items)));
        source.append(el("pre", JSON.stringify(span ? { ...message, span } : message, null, 2)));
        body.append(source);
        return valid ? duration(span) : null;
      });
      const delta = times.includes(null) ? "—" : change(...times);
      values.append(el("strong", "Δ " + delta));
      summary.append(title, values, icon("next"));
      navigateEvents(summary, details, index);
      item.append(summary, body);
      details.push(item);
      list.append(item);
    });
    return { list, details };
  }

  function show(mode) {
    for (const button of modes) pressed(button, button.dataset.mode === mode);
    const complete = mode === "complete";
    const difference = "B − A = " + ms(totals[1] - totals[0]) + " ms";
    const handler = panel("Handler time", difference);
    const chart = el("div", undefined, "time-chart");
    const views = pair.map(request => request.views[mode]);
    pair.forEach((record, i) => chart.append(track(record, complete ? views[i].spans : null, i)));
    if (complete) chart.append(breakdown(views));
    chart.append(el("p", notes[mode]));
    handler.append(chart);
    const result = byId("timing-result");
    result.replaceChildren(handler);
    const status = [difference, notes[mode]];
    if (mode === "totals") {
      const question = panel("Where was the wait?");
      question.append(el("p", "Both lookups succeeded in each request. Did a tool take longer to return suggestions, did the model take longer to answer, or was the time spent outside those calls?", "time-chart"));
      result.append(question);
    } else {
      const checks = panel("Timing rule");
      const events = panel("Compare calls", "Milliseconds · Δ is B minus A");
      events.classList.add("call-comparison");
      const { list, details } = eventList(views);
      views.forEach(({ finding }, i) => {
        const [symbol, description] = outcomes[finding.decision];
        const title = "Request " + "AB"[i] + " · " + description;
        checks.append(assessment(finding, details, "AB"[i], symbol, title));
        status.push(title, finding.reason);
      });
      events.append(list);
      result.append(checks, events);
    }
    byId("timing-status").textContent = status.join(" ");
  }

  byId("shared-answer").textContent = products(pair[0].events.at(-1).shared);
  for (const button of modes) button.onclick = () => show(button.dataset.mode);
  show("totals");
}
