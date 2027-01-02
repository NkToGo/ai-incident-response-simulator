(() => {
  const check = (condition, name) => {
    if (!condition) throw new Error(name);
  };
  const get = selector => document.querySelector(selector);
  const click = selector => get(selector).click();
  const content = selector => get(selector).textContent;
  const records = () => JSON.parse(content("#records"));
  const original = JSON.parse(content("#evidence")).view;
  const saved = JSON.stringify(localStorage);
  const approve = get("#approve");
  const verify = get("#verify");
  const visible = id => !get("#tour").hidden && !get(id).hidden;

  check(get('meta[name="color-scheme"]').content === "dark" &&
        getComputedStyle(document.documentElement).colorScheme === "dark", "dark page and native controls");
  for (const surface of document.querySelectorAll("html, header, .panel, .map, .answers button, aside, label, pre")) {
    const color = getComputedStyle(surface).backgroundColor;
    const rgb = color.match(/^rgb\((\d+), (\d+), (\d+)\)$/);
    check(rgb && rgb.slice(1).every(channel => Number(channel) < 128),
          "dark background for " + (surface.id || surface.tagName) + " got " + color);
  }

  check(visible("#alert") && !document.body.innerText.includes("badAddress") &&
        !document.body.innerText.includes("Blocked") && get("#raw").hidden, "two-field alert");
  for (const answer of ["yes", "no", "unknown"]) {
    click('[data-answer="' + answer + '"]');
    check(visible("#decision") && content("#feedback") && approve.disabled && verify.disabled, "assessment first");
    check(content("#advice").includes("routing") && content("aside").includes("Blocked"), "recorded proposal");
    for (const [key, row] of Object.entries(original.records)) {
      check(JSON.stringify(records()[key]) === JSON.stringify(row.data), "source " + key);
    }
    if (answer !== "unknown") click("#reset");
  }

  click('[value="route"]');
  check(content("#preview").includes("payment:50051") && verify.disabled, "preview only");
  click("#defer");
  check(visible("#outcome") && get("#comparison").hidden && content("#reason").includes("No change"),
        "leave open without applying");
  click("#retry");

  const traces = new Set([original.trace]);
  for (const [action, withhold, passed] of [
    ["restart", false, false], ["route", true, false], ["route", false, true],
  ]) {
    check(visible("#decision") && approve.disabled && verify.disabled && !get("#withhold").checked,
          "fresh approval needed");
    click('[value="' + action + '"]');
    const target = action === "route" ? "payment:50051" : "badAddress:50051";
    check(content("#preview").includes(target), "preview destination");
    verify.dispatchEvent(new Event("click"));
    check(visible("#decision") && verify.disabled, "no premature check");
    click("#approve");
    check(visible("#test") && approve.disabled && !verify.disabled && content("#records").includes(original.trace),
          "approval keeps incident open");
    approve.dispatchEvent(new Event("click"));
    if (withhold) click("#withhold");
    click("#verify");
    const { request, ...evidence } = records();
    check(!traces.has(request.trace) && request.target === target, "new order at approved destination");
    traces.add(request.trace);
    check(assessRecovery(request, evidence).verified === passed &&
          content("#title") === (passed ? "Recovery verified" : "Incident still open"), "verified outcome");
    check(evidence.payments.length === Number(passed) && evidence.receipt.grpc === (action === "route" ? 0 : 13),
          "order and service evidence");
    if (withhold) check(content("#fields").includes("Record withheld"), "missing observation");
    if (passed) check(content("#lesson").includes(request.span), "linked call");
    const savedResult = content("#records");
    verify.dispatchEvent(new Event("click"));
    check(savedResult === content("#records") && verify.disabled, "one check per approval");
    click("#retry");
  }
  click("#reset");
  check(visible("#alert") && !content("#records") && !document.body.innerText.includes("badAddress") &&
        JSON.stringify(localStorage) === saved, "reset and storage isolation");
  document.title = "Replay checks passed";
})();
