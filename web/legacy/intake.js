const form = document.querySelector("#intake");
const fields = document.querySelector("#fields");
const initialFields = fields.innerHTML;
const heading = document.querySelector("#heading");
const description = document.querySelector("#description");
const error = document.querySelector("#error");
const submit = form.querySelector("[type=submit]");
const reset = document.querySelector("#reset");
const edit = document.querySelector("#edit");
const result = document.querySelector("#result");
const runSearch = document.querySelector("#run-search");
const researchStatus = document.querySelector("#research-status");
const findings = document.querySelector("#findings");
const briefPanel = document.querySelector("#brief");
const planTitles = document.querySelector("#plan-titles");
let approvedTitles = "";
const steps = [...document.querySelectorAll(".steps li")];
const examples = [...document.querySelectorAll(".example")];
let pending = null;
let editing = null;
let reviewed = null;

function attachLocation(input, selectedId = "") {
  if (!input) return;
  const label = input.closest("label");
  const group = document.createElement("div");
  group.className = "place-group";
  const wrapper = document.createElement("div");
  wrapper.className = "place-field";
  label.before(group);
  group.append(label, wrapper);
  wrapper.append(input);
  input.id = "place-input";
  label.htmlFor = input.id;
  input.dataset.placeId = selectedId;
  input.autocomplete = "off";
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", "place-options");
  input.setAttribute("aria-expanded", "false");
  const list = document.createElement("ul");
  list.id = "place-options";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Location suggestions");
  list.hidden = true;
  const hint = document.createElement("small");
  hint.id = "place-hint";
  hint.className = "place-hint";
  hint.setAttribute("role", "status");
  const attribution = document.createElement("a");
  attribution.href = "https://www.geonames.org/";
  attribution.target = "_blank";
  attribution.rel = "noopener noreferrer";
  attribution.textContent = "Location data by GeoNames";
  attribution.className = "place-credit";
  input.setAttribute("aria-describedby", hint.id);
  wrapper.append(list, hint, attribution);
  let suggestions = [];
  let activeIndex = -1;
  let timer;
  let generation = 0;

  function close() {
    generation += 1;
    clearTimeout(timer);
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    list.hidden = true;
    activeIndex = -1;
  }

  function choose(item) {
    input.value = item.label;
    input.dataset.placeId = item.id;
    hint.textContent = "";
    close();
  }

  function highlight(index) {
    activeIndex = index;
    for (const [i, option] of [...list.children].entries()) {
      option.setAttribute("aria-selected", String(i === index));
    }
    const option = list.children[index];
    input.setAttribute("aria-activedescendant", option.id);
    option.scrollIntoView({ block: "nearest" });
  }

  async function search(generationAtStart) {
    const value = input.value.trim();
    if (value.length < 2) return;
    try {
      const items = await api("/api/locations?q=" + encodeURIComponent(value));
      if (!input.isConnected || generationAtStart !== generation || input.dataset.placeId) return;
      suggestions = items;
      list.replaceChildren();
      for (const [i, item] of items.entries()) {
        const option = document.createElement("li");
        option.id = "place-option-" + i;
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        option.textContent = item.label;
        option.addEventListener("mousedown", event => event.preventDefault());
        option.addEventListener("click", () => choose(item));
        list.append(option);
      }
      list.hidden = !items.length;
      input.setAttribute("aria-expanded", String(Boolean(items.length)));
      hint.textContent = items.length ? "Choose a city or region." : "No matches. Try a nearby city in India or the United States.";
    } catch {
      if (input.isConnected && generationAtStart === generation) hint.textContent = "Could not load location suggestions. Try again.";
    }
  }

  function schedule() {
    close();
    if (input.dataset.placeId || input.value.trim().length < 2) {
      hint.textContent = "";
      return;
    }
    const revision = generation;
    timer = setTimeout(() => search(revision), 180);
  }

  input.addEventListener("input", () => {
    delete input.dataset.placeId;
    schedule();
  });
  input.addEventListener("focus", schedule);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      close();
    } else if (!list.hidden && ["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      highlight(activeIndex === -1 && step < 0 ? suggestions.length - 1 :
        (activeIndex + step + suggestions.length) % suggestions.length);
    } else if (event.key === "Enter" && !list.hidden && activeIndex >= 0) {
      event.preventDefault();
      choose(suggestions[activeIndex]);
    }
  });
}

attachLocation(fields.querySelector('[name="location"]'));

function step(index) {
  steps.forEach((item, i) => {
    if (i === index) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  });
}

function showError(message = "") {
  error.hidden = !message;
  error.textContent = message;
}

function showRequest(request = {}, message = "", id = null) {
  reviewed = null;
  editing = id;
  pending = null;
  step(0);
  heading.textContent = "Who are you hiring?";
  description.textContent = "Enter the role and location you want to research.";
  fields.innerHTML = initialFields;
  for (const input of fields.querySelectorAll("input, select")) input.value = request[input.name] ?? "";
  attachLocation(fields.querySelector('[name="location"]'), request.place_id || request.placeId);
  form.hidden = false;
  result.hidden = true;
  reset.hidden = true;
  submit.textContent = "Review request";
  showError(message);
  fields.querySelector("input").focus();
}

function render(data) {
  showError();
  if (data.status === "edit") {
    showRequest(data.request, "Enter a specific job title and a city or region.", data.id);
    return;
  }
  if (data.status === "clarify") {
    pending = data;
    step(1);
    heading.textContent = "Narrow the search";
    description.textContent = data.request.role + " in " + data.request.location;
    fields.replaceChildren();
    for (const [key, question] of Object.entries(data.questions)) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      label.textContent = question;
      input.name = key;
      input.required = true;
      input.maxLength = 120;
      if (key === "location") input.value = data.request.location;
      label.append(input);
      fields.append(label);
    }
    attachLocation(fields.querySelector('[name="location"]'), data.request.place_id);
    submit.textContent = "Confirm details";
    reset.hidden = false;
  } else {
    pending = null;
    step(2);
    heading.textContent = "Search plan";
    description.textContent = "Check the titles the agent may search, then run it. It chooses which sources to call.";
    document.querySelector("#result-role").textContent = data.request.role;
    document.querySelector("#result-location").textContent = data.request.location;
    const plan = data.plan || { titles: [data.request.role], window_days: 30, web_search: false, rationale: "" };
    approvedTitles = plan.titles.join(", ");
    planTitles.value = approvedTitles;
    document.querySelector("#plan-note").textContent = "Starts with the last " + plan.window_days +
      " days and broadens at most twice if it finds fewer than " + plan.minimum + " ads. Sources: company career boards" +
      (plan.web_search ? " and Google Jobs (LinkedIn, Indeed, Naukri and others)." : " only.") +
      (plan.rationale ? " Planner: " + plan.rationale : "");
    edit.onclick = () => showRequest(data.request, "", data.id);
    form.hidden = true;
    result.hidden = false;
    reviewed = data.id;
    findings.hidden = true;
    briefPanel.hidden = true;
    runSearch.disabled = false;
    researchStatus.textContent = "";
    loadResearch(data.id);
  }
  heading.focus();
}

function displayResearch(data) {
  findings.hidden = false;
  document.querySelector("#findings-summary").textContent =
    data.matched + " matching listings from the past " + data.window_days +
    " days across " + data.checked.length + " sources.";
  document.querySelector("#coverage").textContent =
    data.with_pay + " of " + data.evidence.length + " listings state pay. " +
    "Counts reflect the sources checked. " +
    (Object.keys(data.board_errors).length ? "Some boards could not be reached. " : "") +
    (data.detail_errors ? data.detail_errors + " pay detail requests failed." : "");
  const searchSteps = document.querySelector("#search-steps");
  searchSteps.replaceChildren();
  const tools = { search_company_boards: "Company boards", search_web_jobs: "Google Jobs" };
  for (const call of data.calls || []) {
    const item = document.createElement("li");
    const scope = call.tool === "search_web_jobs" ? "page " + call.page : call.window_days + " days";
    item.textContent = "Round " + (call.round + 1) + " · " + (tools[call.tool] || call.tool) + " · " + call.title +
      " · " + scope + " · " + (call.error ? call.error : call.new + " new of " + call.returned) +
      " · chosen by " + (call.chosen_by === "model" ? "the model" : "fallback rules");
    if (call.error) item.dataset.rejected = "";
    searchSteps.append(item);
  }
  document.querySelector("#boards").textContent = [
    ...data.checked, ...Object.entries(data.board_errors).map(([board, error]) => board + " (" + error + ")")
  ].join(" · ");
  const evidenceList = document.querySelector("#evidence-list");
  evidenceList.replaceChildren();
  for (const [index, posting] of data.evidence.entries()) {
    const item = document.createElement("li");
    item.id = "posting-" + (index + 1);
    const link = document.createElement("a");
    const info = document.createElement("small");
    const date = new Date(posting.published).toLocaleDateString(undefined, { dateStyle: "medium" });
    link.href = posting.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = (index + 1) + ". " + posting.title;
    const source = posting.source + (posting.via ? " via " + posting.via : "");
    info.textContent = [posting.employer, posting.location, source, posting.undated ? "date not given" : posting.date_estimated ? "about " + date : date]
      .join(" · ");
    item.append(link, info);
    evidenceList.append(item);
  }
  if (data.brief) displayBrief(data.brief);
}

function references(element, ids) {
  for (const id of ids) {
    const link = document.createElement("a");
    link.href = "#posting-" + id;
    link.textContent = String(id);
    link.setAttribute("aria-label", "Posting " + id);
    link.className = "evidence-ref";
    element.append(link);
  }
}

function findingList(selector, items, denominator) {
  const list = document.querySelector(selector);
  list.replaceChildren();
  for (const item of items) {
    const row = document.createElement("li");
    const count = denominator ? item.count + "/" + denominator : item.count;
    row.textContent = item.label + " · " + count + " · " + item.confidence;
    references(row, item.evidence);
    list.append(row);
  }
}

function displayBrief(brief) {
  briefPanel.hidden = false;
  const path = "/api/intakes/" + reviewed + "/research/export/";
  document.querySelector("#export-json").href = path + "json";
  document.querySelector("#export-md").href = path + "md";
  document.querySelector("#brief-outlook").textContent = brief.hiring_outlook;
  document.querySelector("#brief-reason").textContent =
    brief.outlook_confidence + " confidence. " + brief.outlook_reason;
  document.querySelector("#brief-summary").textContent = brief.summary.replace(/\s*\[\[[a-z0-9_.\-]+\]\]/g, "");
  const demand = document.querySelector("#brief-demand");
  demand.textContent = brief.recent_7_days.count + " of " + brief.matched_postings +
    " postings appeared in the last seven days · " + brief.recent_7_days.confidence;
  references(demand, brief.recent_7_days.evidence);
  findingList("#brief-employers", brief.top_employers);
  const pay = document.querySelector("#brief-pay");
  if (brief.pay_band) {
    const band = brief.pay_band;
    const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
    const period = band.interval === "1 HOUR" ? "per hour" : "per year";
    pay.textContent = band.currency + " " + number.format(band.lower) + "–" + number.format(band.upper) +
      " " + period + " · Median " + number.format(band.median) + " · " + band.count +
      " postings · " + band.confidence + " confidence";
    references(pay, band.evidence);
  } else if (brief.pay_values && brief.pay_values.length) {
    pay.textContent = brief.recommended_pay;
    references(pay, brief.pay_values.flatMap((item) => item.evidence));
  } else {
    pay.textContent = "Insufficient comparable pay for a salary band.";
  }
  document.querySelector("#brief-skills-coverage").textContent = brief.skills.length
    ? "Based on " + brief.skill_postings + " posting excerpts."
    : "No skills could be verified from " + brief.skill_postings + " posting excerpts.";
  findingList("#brief-skills", brief.skills, brief.skill_postings);
  document.querySelector("#brief-recommendations").textContent = brief.recommended_title
    ? "Suggested title: " + brief.recommended_title + ". Salary band: " + brief.recommended_pay.replace(/\.$/, "") + ". " +
      (brief.recommended_skills.length ? "Lead with: " + brief.recommended_skills.join(", ") + "." : "Skill evidence is limited.")
    : "Insufficient evidence for a recommendation.";
  const notes = document.querySelector("#brief-notes");
  notes.replaceChildren();
  const clarifications = (brief.clarifications || []).flatMap((round, i) =>
    Object.entries(round).map(([key, value]) => {
      const question = brief.clarification_questions?.[i]?.[key] || key;
      return "Clarification · " + question + " — " + value;
    }));
  const author = "Summary written by the " + (brief.written_by === "model" ? "model from the computed figures." : "fallback template.");
  for (const text of [...brief.notes, author, ...clarifications]) {
    const item = document.createElement("li");
    item.textContent = text;
    notes.append(item);
  }
}

async function loadResearch(id) {
  try {
    const data = await api("/api/intakes/" + id + "/research");
    if (reviewed === id && data) displayResearch(data);
  } catch (problem) {
    if (reviewed === id) researchStatus.textContent = problem.message;
  }
}

runSearch.addEventListener("click", async () => {
  const id = reviewed;
  if (!id || runSearch.disabled) return;
  runSearch.disabled = true;
  researchStatus.textContent = "The agent is searching job sources and writing the brief. This can take a minute…";
  const titles = planTitles.value.split(",").map(title => title.trim()).filter(Boolean);
  const changed = titles.join(", ") !== approvedTitles;
  try {
    const data = await api("/api/intakes/" + id + "/research", "POST", changed ? { titles } : undefined);
    if (reviewed !== id) return;
    if (changed) approvedTitles = titles.join(", ");
    displayResearch(data);
    researchStatus.textContent = "Search saved.";
  } catch (problem) {
    if (reviewed === id) {
      if (problem.status === 401) {
        showAuth();
        return;
      }
      const saved = briefPanel.hidden ? "" : " Your last saved brief is still available.";
      researchStatus.textContent = problem.message + saved;
    }
  } finally {
    if (reviewed === id) runSearch.disabled = false;
  }
});

reset.addEventListener("click", () => showRequest());
for (const example of examples) {
  example.addEventListener("click", () => showRequest(example.dataset));
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  const values = Object.fromEntries(new FormData(form));
  for (const key of Object.keys(values)) values[key] = values[key].trim();
  for (const key of ["seniority", "work_mode", "currency"]) if (!values[key]) delete values[key];
  if (Object.values(values).some(value => !value)) {
    showError("Complete each field to continue.");
    return;
  }
  const locationField = fields.querySelector('[name="location"]');
  const placeId = locationField?.dataset.placeId || null;
  if (locationField && !placeId) {
    showError("Select a city or region from the location suggestions.");
    locationField.focus();
    return;
  }
  const path = pending ? "/api/intakes/" + pending.id + "/answers" : editing ? "/api/intakes/" + editing : "/api/intakes";
  const body = pending ? { pause_id: pending.pause_id, answers: values, place_id: placeId } :
    { ...values, place_id: placeId };
  const controls = [submit, reset, ...examples, ...fields.querySelectorAll("input")];
  controls.forEach(control => { control.disabled = true; });
  form.setAttribute("aria-busy", "true");
  showError();
  try {
    const response = await fetch(path, {
      method: editing && !pending ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    if (response.status === 401) { showAuth(); return; }
    if (!response.ok) {
      showError(typeof data.detail === "string" ? data.detail : "Check the fields and try again.");
      return;
    }
    render(data);
  } catch {
    showError("Could not reach the app. Try again.");
  } finally {
    controls.forEach(control => { control.disabled = false; });
    form.removeAttribute("aria-busy");
  }
});


const auth = document.querySelector("#auth");
const authForm = document.querySelector("#auth-form");
const dashboard = document.querySelector("#dashboard");
const editor = document.querySelector("#editor");
const accountControls = document.querySelector(".account-controls");
const list = document.querySelector("#search-list");
const query = document.querySelector("#query");
const filter = document.querySelector("#filter");
const statuses = {
  clarify: "Needs clarification",
  edit: "Needs edits",
  ready: "Ready for search",
  brief: "Brief ready",
};
let register = false;
let searches = [];

async function api(path, method = "GET", payload) {
  const response = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const message = response.status >= 500 ? "The workspace could not complete the request. Try again." :
      "Check the fields and try again.";
    const problem = new Error(typeof data?.detail === "string" ? data.detail : message);
    problem.status = response.status;
    throw problem;
  }
  return response.json();
}

function notice(id, message = "") {
  const element = document.querySelector(id);
  element.textContent = message;
  element.hidden = !message;
}

function authMode(create) {
  register = create;
  const title = create ? "Create your account" : "Sign in";
  document.querySelector("#auth-heading").textContent = title;
  document.querySelector("#name-field").hidden = !create;
  authForm.elements.name.required = create;
  authForm.elements.password.minLength = create ? 12 : 1;
  authForm.elements.password.autocomplete = create ? "new-password" : "current-password";
  authForm.querySelector("[type=submit]").textContent = title;
  document.querySelector("#auth-toggle").textContent = create ? "Back to sign in" : "Create an account";
  notice("#auth-error");
}

function showAuth() {
  authForm.reset();
  authMode(false);
  auth.hidden = false;
  dashboard.hidden = editor.hidden = accountControls.hidden = true;
  searches = [];
  list.replaceChildren();
  pending = editing = null;
}

function displayAccount(account) {
  document.querySelector("#account-name").textContent = account.name;
  accountControls.hidden = false;
  auth.hidden = true;
}

function openSearch(search) {
  if (search.archived) return;
  dashboard.hidden = true;
  editor.hidden = false;
  showRequest();
  if (search) render(search);
}

function rowButton(label, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", action);
  return button;
}

function renderSearches() {
  const active = searches.filter(search => !search.archived);
  document.querySelector("#active-count").textContent = active.length;
  document.querySelector("#clarify-count").textContent = active.filter(search => search.status === "clarify").length;
  document.querySelector("#ready-count").textContent = active.filter(search => search.has_brief).length;
  const phrase = query.value.trim().toLowerCase();
  const selected = filter.value;
  const visible = searches.filter(search => {
    const correctStatus = selected === "archived" ? search.archived
      : !search.archived && (selected === "active" || (search.has_brief ? "brief" : search.status) === selected);
    const title = search.request.role + " " + search.request.location;
    return correctStatus && title.toLowerCase().includes(phrase);
  });
  document.querySelector("#empty").textContent = visible.length ? ""
    : searches.length ? "No searches match these filters." : "Your searches will appear here. Start with a role and location.";
  list.replaceChildren();
  for (const search of visible) {
    const row = document.createElement("li");
    row.className = "search-item";
    const summary = document.createElement("div");
    const title = document.createElement("strong");
    const location = document.createElement("small");
    const date = document.createElement("small");
    title.textContent = search.request.role;
    location.textContent = search.request.location;
    date.textContent = "Updated " + new Date(search.updated).toLocaleDateString(undefined, { dateStyle: "medium" });
    summary.append(title, location, date);
    const status = document.createElement("span");
    status.className = "search-status";
    status.dataset.status = search.archived ? "archived" : search.has_brief ? "brief" : search.status;
    status.textContent = search.archived ? "Archived" : statuses[status.dataset.status];
    const actions = document.createElement("div");
    actions.className = "actions";
    if (!search.archived) {
      actions.append(rowButton(search.status === "clarify" ? "Resume" : "Open", () => openSearch(search)));
    }
    const manage = rowButton(search.archived ? "Restore" : "Archive", async () => {
      manage.disabled = true;
      try {
        await api("/api/intakes/" + search.id, "PATCH", { archived: !search.archived });
        await loadDashboard();
        filter.focus();
      } catch (problem) {
        if (problem.status === 401) showAuth();
        else notice("#dashboard-error", problem.message);
      } finally {
        manage.disabled = false;
      }
    });
    actions.append(manage);
    row.append(summary, status, actions);
    list.append(row);
  }
}

async function loadDashboard() {
  reviewed = null;
  editor.hidden = true;
  dashboard.hidden = false;
  notice("#dashboard-error");
  try {
    searches = await api("/api/intakes");
    renderSearches();
  } catch (problem) {
    if (problem.status === 401) showAuth();
    else notice("#dashboard-error", problem.message);
  }
}

document.querySelector("#auth-toggle").addEventListener("click", () => authMode(!register));
authForm.addEventListener("submit", async event => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(authForm));
  if (!register) delete values.name;
  const buttons = [...authForm.querySelectorAll("button")];
  buttons.forEach(button => { button.disabled = true; });
  notice("#auth-error");
  try {
    displayAccount(await api(register ? "/api/register" : "/api/login", "POST", values));
    authForm.reset();
    query.value = "";
    filter.value = "active";
    await loadDashboard();
    if (!dashboard.hidden) document.querySelector("#dashboard-title").focus();
  } catch (problem) {
    notice("#auth-error", problem.message);
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
});

document.querySelector("#new-search").addEventListener("click", () => {
  dashboard.hidden = true;
  editor.hidden = false;
  showRequest();
});
document.querySelector("#back").addEventListener("click", async () => {
  await loadDashboard();
  if (!dashboard.hidden) document.querySelector("#dashboard-title").focus();
});
document.querySelector("#logout").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await api("/api/logout", "POST");
    showAuth();
    authForm.elements.email.focus();
  } catch (problem) {
    await loadDashboard();
    notice("#dashboard-error", problem.message);
  } finally {
    button.disabled = false;
  }
});
query.addEventListener("input", renderSearches);
filter.addEventListener("change", renderSearches);

api("/api/account").then(async account => {
  displayAccount(account);
  await loadDashboard();
}).catch(problem => {
  showAuth();
  if (problem.status !== 401) notice("#auth-error", problem.message);
});
