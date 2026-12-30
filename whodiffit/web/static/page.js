// Shows what is new while a case has no report yet (docs/DESIGN.md section 4).
// Everything goes into the page as text, never as HTML.
const page = document.querySelector("main");
const address = `/api/cases/${page.dataset.case}`;
const at = (id) => document.getElementById(id);
let last = Number(page.dataset.lastStep);
let shown = "";

function made(tag, looks, ...inside) {
  const element = document.createElement(tag);
  if (looks) element.className = looks;
  element.append(...inside); // a string becomes text
  return element;
}

async function read(path) {
  const reply = await fetch(address + path, { signal: AbortSignal.timeout(10_000) });
  if (!reply.ok) throw new Error();
  return reply.json();
}

function causeRow(cause) {
  const name = cause.label ?? "Not labelled yet";
  const looks = (cause.label ?? "open").toLowerCase().replaceAll(" ", "-");
  const about = made("div", "cause", made("p", "", made("span", `label ${looks}`, name), ` Cause ${cause.id}`));
  about.append(...cause.settings.map((setting) => made("p", "data", setting)));
  if (cause.reason) about.append(made("p", "soft", cause.reason));
  const fields = cause.proof.map((field) =>
    made("div", field.is, made("dt", "", field.name), made("dd", "", field.result)));
  return made("li", "", about, made("dl", "proof", ...fields));
}

function testRow(test) {
  const cells = [
    test.id,
    test.kind + (test.round ? `, round ${test.round}` : ""),
    test.setup,
    test.differences.join(", ") || "nothing",
    test.state + (test.reason ? `: ${test.reason}` : ""),
    test.result ?? "none",
  ];
  return made("tr", "", ...cells.map((cell) => made("td", "", String(cell))));
}

function stepRow(step) {
  const title = made("summary", "", `${step.number}. ${step.title}`);
  if (step.tools) title.append(": ", made("span", "data", step.tools));
  const text = made("pre", "", step.text);
  text.tabIndex = 0;
  return made("li", "", made("details", "", title, text));
}

function show(found) {
  // Only when something changed, so that a selection in the page is kept.
  const now = JSON.stringify([found.causes, found.tests]);
  if (now === shown) return;
  shown = now;
  at("cause-rows").replaceChildren(...found.causes.map(causeRow));
  at("no-cause").hidden = found.causes.length > 0;
  at("cause-list").hidden = found.causes.length === 0;
  at("test-rows").replaceChildren(...found.tests.map(testRow));
  at("test-part").hidden = found.tests.length === 0;
}

async function look() {
  try {
    const found = await read("");
    // Another state changes more than the lists: why the case stopped, and what to do next.
    if (found.has_report || found.state !== page.dataset.state) return location.reload();
    const steps = await read(`/steps?after=${last}`);
    show(found);
    if (steps.length) {
      at("step-rows").append(...steps.map(stepRow));
      at("step-part").hidden = false;
      last = steps.at(-1).number;
      at("news").textContent = steps.map((step) => step.title).join(". ");
    }
    at("too-old").hidden = true;
  } catch {
    at("too-old").hidden = false;
  }
  setTimeout(look, 2000);
}

setTimeout(look, 2000);
