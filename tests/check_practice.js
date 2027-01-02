(() => {
  const get = selector => document.querySelector(selector);
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
  };
  const click = selector => get(selector).click();
  const choose = name => click("[data-choice=" + name + "]");
  const evidence = () => JSON.parse(get("#practice-records").textContent);
  const saved = JSON.stringify(localStorage);
  const original = get("#agent-recordings").textContent;
  const tour = get("#tour");
  const reset = () => click(tour ? "#reset" : "#practice-reset");
  function step(number) {
    check(get("#practice li[aria-current]").textContent.startsWith(number) &&
          document.activeElement === get("#practice-title") && !get("#practice-details").open,
          "progress and focus at step " + number);
    check(get("#practice-details").hidden === (number === 1), "evidence visibility");
  }
  function dark(selector) {
    for (const element of document.querySelectorAll(selector)) {
      const color = getComputedStyle(element).backgroundColor;
      const rgb = color.match(/^rgb\((\d+), (\d+), (\d+)\)$/);
      check(rgb && rgb.slice(1).every(channel => Number(channel) < 128), "light surface " + element.className + color);
    }
  }

  check(get('meta[name="color-scheme"]').content === "dark" &&
        getComputedStyle(document.documentElement).colorScheme === "dark", "native controls");
  if (tour) {
    click("[data-answer=unknown]");
    click("[value=route]");
    click("#approve");
    check(!get("#verify").disabled, "checkout check is ready");
  } else {
    dark("html, header, .panel, .flow, .node, .switch, .badge, dialog, pre, .actions, #reason");
    click("#open-agent");
    click("[data-stop=all]");
    click("#open-timing");
    click("[data-mode=complete]");
    dark(".agent-task, .assessment, .citations button, .axis");
  }

  click("[data-incident=loop]");
  check(tour ? tour.hidden && get("#verify").disabled : get("#agent-view").hidden && get("#compare").hidden,
        "checkout and agent controls isolated");
  for (const answer of ["failed", "success", "unknown"]) {
    step(1);
    check(!get("#practice-records").textContent && !get("#practice").innerText.includes("Lens Cleaning Kit"),
          "no early search results");
    dark(".practice-graphic, #practice-options button");
    choose(answer);
    step(2);
    check(JSON.stringify(evidence()) === JSON.stringify(JSON.parse(original).requests[1].events), "recorded searches");
    if (answer !== "unknown") reset();
  }
  for (const [action, count, size] of [["first", 2, 2], ["repeat", 4, 0], ["common", 2, 1]]) {
    get("#practice-details").open = true;
    choose(action);
    step(3);
    const { simulated, reference } = evidence();
    check(simulated.searches === count && simulated.reply.length === size, action);
    const match = JSON.stringify(reference.shared) === JSON.stringify(simulated.reply);
    check(match === (action === "common") && match === get("#practice-title").textContent.includes("match"), "answer check");
    if (!match) choose("retry");
  }
  choose("next");
  check(get("[data-incident=slow]").getAttribute("aria-pressed") === "true", "next case");
  for (const answer of ["searches", "reply", "unknown"]) {
    step(1);
    check(!get("#practice").innerText.includes("1002.066") && !get("#practice-records").textContent, "totals only");
    choose(answer);
    step(2);
    check(evidence()[1].spans.length === 5 && get("#practice-data").textContent.includes("0.241 ms → 1002.066 ms"),
          "paired final calls");
    if (answer !== "unknown") reset();
  }
  for (const [action, expected] of [["instant", 1070982], ["half", 589638], ["match", 88846]]) {
    choose(action);
    step(3);
    check(evidence().estimated_us === expected &&
          (expected < 250000) === get("#practice-title").textContent.includes("meets"), action);
    check(get("#practice-context").textContent.includes("No new request"), "estimate only");
    if (action !== "match") choose("retry");
  }
  choose("next");
  if (tour) {
    check(!tour.hidden && !get("#alert").hidden && get("#approve").disabled && get("#verify").disabled,
          "no previous checkout approval");
  } else {
    check(!get("#checkout-view").hidden && !get("#compare").hidden, "checkout restored");
    click("#open-agent");
    check(!get("#timing-view").hidden && get("[data-mode=complete]").getAttribute("aria-pressed") === "true",
          "full comparison preserved");
  }
  check(saved === JSON.stringify(localStorage) && original === get("#agent-recordings").textContent,
        "practice leaves history and recordings intact");
  document.title = "Replay checks passed";
})();
