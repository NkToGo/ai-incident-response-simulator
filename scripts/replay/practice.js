"use strict";

function createPractice({ names, requests, timing }) {
  const part = name => document.getElementById("practice-" + name);
  const write = (name, value) => { part(name).textContent = value; };
  const make = (tag, value) => {
    const node = document.createElement(tag);
    node.textContent = value;
    return node;
  };
  const items = ids => ids.map(id => names[id]).join(" · ");
  const ms = us => (us / 1000).toFixed(3) + " ms";

  function screen(step, title, context, source, question, feedback) {
    document.querySelectorAll("#practice li").forEach((item, index) => {
      item.classList.toggle("done", index < step - 1);
      if (index === step - 1) item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
    write("title", title);
    write("context", context);
    write("source", source);
    write("question", question);
    write("feedback", feedback);
    for (const id of ["options", "chart", "data", "records"]) part(id).replaceChildren();
    part("details").hidden = step === 1;
    part("details").open = false;
    part("title").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  function choice(key, label, action) {
    const option = make("button", label);
    option.dataset.choice = key;
    option.append(make("span", "›"));
    option.lastChild.setAttribute("aria-hidden", "true");
    option.onclick = action;
    part("options").append(option);
  }

  function row(label, value) {
    const line = document.createElement("div");
    line.append(make("span", label), make("strong", value));
    part("data").append(line);
  }

  function compare(first, second) {
    for (const [label, value] of [first, second]) {
      const entry = document.createElement("div");
      entry.append(make("span", label), make("strong", value));
      part("chart").append(entry);
    }
  }

  function bars(labelA, a, labelB, b) {
    compare([labelA, ms(a)], [labelB, ms(b)]);
    [...part("chart").children].forEach((entry, i) => {
      const track = document.createElement("div");
      const fill = document.createElement("div");
      fill.style.width = 100 * [a, b][i] / Math.max(a, b) + "%";
      track.append(fill);
      entry.append(track);
    });
  }

  function again(retry, next, label) {
    choice("retry", "Try another change", retry);
    choice("next", "Next case · " + label, () => document.querySelector(next).click());
  }

  const [reference, stuck] = requests;
  const calls = stuck.events.filter(event => event.event === "requested");
  const results = calls.map(call => stuck.events.find(event =>
    event.event === "completed" && event.call === call.call).items);

  function noAnswer() {
    screen(1, "The assistant never answered", "A shopper wants one accessory recommended for both telescopes.",
      "Recorded request", "Did the search service fail?", "Choose an answer to reveal what came back from each search.");
    compare(["Searches requested", calls.length], ["Reply to shopper", "None"]);
    row("Telescopes", stuck.products.map(id => names[id]).join(" + "));
    row("Assistant error", stuck.events.at(-1).status);
    choice("failed", "Yes, the error proves it.", () => showSearches("The error came from the assistant. Each search returned items."));
    choice("unknown", "We need to see the returns.", () => showSearches("Right. The error alone can’t tell us which part failed."));
    choice("success", "No, it sent four requests.", () => showSearches("A request doesn’t guarantee a return. Here all four did return."));
  }

  function showSearches(feedback) {
    screen(2, "Two searches were enough", "Compare the first two lists. Look for an accessory they have in common.",
      "Recorded searches", "How should the assistant finish?", feedback + " Try a response in the simulator.");
    compare(["Searches completed", results.length], ["Distinct telescopes", new Set(calls.map(call => call.product)).size]);
    calls.forEach((call, index) => {
      const first = calls.findIndex(other => other.product === call.product);
      const repeated = first < index && JSON.stringify(results[first]) === JSON.stringify(results[index]);
      row((index + 1) + " · " + names[call.product], repeated ? "Same as search " + (first + 1) : items(results[index]));
    });
    write("records", JSON.stringify(stuck.events, null, 2));
    choice("repeat", "Repeat both searches.", () => testAnswer("repeat"));
    choice("first", "Send the entire first list.", () => testAnswer("first"));
    choice("common", "Send only the item on both lists.", () => testAnswer("common"));
  }

  function testAnswer(action) {
    const shared = results[0].filter(id => results[1].includes(id));
    const reply = action === "common" ? shared : action === "first" ? results[0] : [];
    const expected = reference.events.at(-1).shared;
    const matches = reply.length === expected.length && expected.every(id => reply.includes(id));
    const count = action === "repeat" ? calls.length : 2;
    screen(3, matches ? "The shopper gets a match" : "The request is still open",
      "Check the simulated reply against a separate successful recording.",
      "Simulated response", matches ? "Both lists support the answer" : "Why this falls short",
      matches ? "The assistant used both results and stopped after two searches. Its answer matches the successful request."
        : reply.length ? "The first list includes an item missing from the second. The shopper asked for a match."
        : "The same two lists came back again. The assistant used all four searches without giving an answer.");
    compare(["Searches before", calls.length], ["Searches in test", count]);
    row("Simulated reply", items(reply) || "None");
    row("Recorded success", items(expected));
    write("records", JSON.stringify({ simulated: { searches: count, reply }, reference: reference.events.at(-1) }, null, 2));
    again(() => showSearches("Start with the same four recorded searches."), "[data-incident=slow]", "Slow reply");
  }

  const [fast, slow] = timing;
  const target = 250000;
  function breakdown(request) {
    const spans = request.views.complete.spans;
    const duration = span => span.end_us - span.start_us;
    const sum = list => list.reduce((total, span) => total + duration(span), 0);
    return {
      setup: sum(spans.slice(0, -1).filter(span => span.kind === "model")),
      searches: sum(spans.filter(span => span.kind === "tool")),
      reply: duration(spans.at(-1)),
      other: request.elapsed_us - sum(spans),
    };
  }
  const baseline = breakdown(fast);
  const delayed = breakdown(slow);

  function slowReply() {
    screen(1, "The right answer took longer", "Two shoppers got the same recommendation. One waited much longer.",
      "Recorded response times", "Where did the extra time go?", "Choose an answer to reveal the individual calls.");
    bars("Request A", fast.elapsed_us, "Request B", slow.elapsed_us);
    row("Extra wait", ms(slow.elapsed_us - fast.elapsed_us));
    row("Both received", items(slow.events.at(-1).shared));
    choice("searches", "Searching the product lists.", () => showTimes("The searches actually finished faster in B."));
    choice("reply", "Preparing the final reply.", () => showTimes("The intervals confirm your guess. The totals alone couldn’t show it."));
    choice("unknown", "We need the time for each call.", () => showTimes("Right. The totals only show how long the whole request took."));
  }

  function showTimes(feedback) {
    screen(2, "Compare the calls", "Read each pair from A to B. The last call prepared the shopper’s reply.",
      "Recorded response times", "Can you get B under 250 ms?", feedback + " Try changing one part of B while keeping the rest fixed.");
    bars("Request A", fast.elapsed_us, "Request B", slow.elapsed_us);
    for (const [key, label] of [["setup", "Planning"], ["searches", "Searches"], ["reply", "Final reply"], ["other", "Other time"]]) {
      row(label, ms(baseline[key]) + " → " + ms(delayed[key]));
    }
    write("records", JSON.stringify(timing.map(request => ({
      request: request.request, elapsed_us: request.elapsed_us, spans: request.views.complete.spans,
    })), null, 2));
    choice("instant", "Make both searches instant.", () => estimate("Searches", delayed.searches, 0));
    choice("match", "Use A’s time for the final reply.", () => estimate("Final reply", delayed.reply, baseline.reply));
    choice("half", "Cut the final reply time in half.", () => estimate("Final reply", delayed.reply, Math.round(delayed.reply / 2)));
  }

  function estimate(label, before, after) {
    const total = slow.elapsed_us - before + after;
    const met = total < target;
    screen(3, met ? "The estimate meets the target" : "The estimate is still too slow",
      "This is a what-if calculation. No new request ran.",
      "Estimated response time", met ? "What to investigate next" : "Why the wait remains",
      met ? "The final call accounts for most of B’s time. Inspect that step, then time a fresh request before claiming recovery."
        : after === 0 ? "Even removing both searches leaves the slow final call in place."
        : "Half of the final call alone still exceeds the practice target. Try the time recorded for A.");
    bars("Recorded B", slow.elapsed_us, "Estimated B", total);
    row(label, ms(before) + " → " + ms(after));
    row("Time saved", ms(before - after));
    row("Practice target", "Under 250 ms");
    write("records", JSON.stringify({ recorded_us: slow.elapsed_us, step: label, before_us: before,
      after_us: after, estimated_us: total }, null, 2));
    again(() => showTimes("Start from the original response times."), "[data-incident=checkout], #open-checkout", "Checkout");
  }

  return incident => {
    document.getElementById("practice").hidden = false;
    const start = incident === "loop" ? noAnswer : slowReply;
    part("reset").onclick = start;
    start();
  };
}
