"use strict";
const $ = (id) => document.getElementById(id);
function el(tag, value, cls) {
  const node = document.createElement(tag);
  if (value !== undefined && value !== null) node.textContent = value;
  if (cls) node.className = cls;
  return node;
}
function btn(label, handler, cls) {
  const b = el("button", label, cls);
  b.type = "button";
  b.addEventListener("click", handler);
  return b;
}
function link(label, url) {
  const a = el("a", label, "button secondary");
  a.href = url;
  return a;
}
function koreanDate(date = new Date()) {
  const parts = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  return ["year", "month", "day"]
    .map((k) => parts.find((p) => p.type === k).value)
    .join("-");
}
const today = () => koreanDate();
let user,
  csrf = "",
  state = {},
  page = "dashboard",
  selectedDay = today(),
  calendarMonth = selectedDay.slice(0, 7),
  filters = {},
  flashTimer;
const admin = () => user?.role === "admin";
const rows = (key) => (Array.isArray(state[key]) ? state[key] : []);
const lookup = (key, id) => rows(key).find((r) => String(r.id) === String(id));
const money = (value) => Number(value).toLocaleString("ko-KR") + "원";
const displayStatus = (v) => statuses[v] || v || "—";
function describe(key, row) {
  if (!row) return "—";
  const ref = (field) =>
    describe(references[field], lookup(references[field], row[field]));
  switch (key) {
    case "students":
      return row.name + " · " + row.grade;
    case "classes":
      return row.name + " · " + row.level;
    case "enrollments":
      return ref("student_id") + " / " + ref("class_id") +
        " · " + row.start_date + " ~ " + (row.end_date || "종료일 미정");
    case "sessions":
      return row.date + " " + row.start + " / " + ref("class_id");
    case "payments":
      return row.date + " " + money(row.amount) + " / " + ref("invoice_id");
    case "invoices":
      return row.month + " / " + ref("enrollment_id");
    case "units":
      return ref("book_id") + " / " + row.title;
    case "absences":
      return ref("enrollment_id") + " / " + ref("session_id");
    default:
      return row.name || row.title || String(row.id);
  }
}
function shown(row, key) {
  const v = row[key];
  if (v === null || v === undefined || v === "") return "—";
  if (references[key])
    return describe(references[key], lookup(references[key], v));
  if (["amount", "monthly_fee", "paid", "balance"].includes(key))
    return money(v);
  if (key === "channels") return Array.isArray(v) ? v.join(", ") : String(v);
  if (key === "availability")
    return Array.isArray(v) && v.length
      ? v.map((s) => s.date + " " + s.start + "–" + s.end).join(", ")
      : "시간 미정";
  return displayStatus(String(v));
}
function flash(msg) {
  clearTimeout(flashTimer);
  $("flash").textContent = msg;
  flashTimer = setTimeout(() => {
    $("flash").textContent = "";
  }, 4200);
}
async function api(path, body, requestKey) {
  const options = {
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json" },
  };
  if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    if (csrf) options.headers["X-CSRF-Token"] = csrf;
    options.body = JSON.stringify(body);
  }
  if (requestKey) options.headers["Idempotency-Key"] = requestKey;
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch (cause) {
    const error = new Error(
      "연결이 끊겼습니다. 같은 내용으로 다시 저장하면 처리 결과를 확인합니다.",
    );
    error.network = true;
    throw error;
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== "login") signedOut();
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "요청을 처리하지 못했습니다.",
    );
  }
  return data;
}
function signedOut() {
  user = null;
  csrf = "";
  state = {};
  filters = {};
  page = "dashboard";
  selectedDay = today();
  calendarMonth = selectedDay.slice(0, 7);
  if ($("editor").open) $("editor").close();
  $("editor-body").replaceChildren();
  $("main").replaceChildren();
  $("navigation").replaceChildren();
  $("identity").textContent = "";
  $("flash").textContent = "";
  $("demo").hidden = true;
  $("workspace").hidden = true;
  $("login-view").hidden = false;
  $("login-error").textContent = "";
  $("login-form").reset();
  $("login-form").elements.username.focus();
}
async function refresh() {
  state = await api("state");
  $("demo").hidden = !state.demo;
  render();
}
async function enter(session) {
  user = session.user;
  csrf = session.csrf;
  $("identity").textContent = user.name + " · " + (admin() ? "관리자" : "교사");
  $("login-view").hidden = true;
  $("workspace").hidden = false;
  const nav = $("navigation");
  nav.replaceChildren();
  for (const [key, [name]] of Object.entries(pages)) {
    if (!admin() && ["billing", "public"].includes(key)) continue;
    const b = btn(name, () => go(key));
    b.dataset.page = key;
    nav.append(b);
  }
  try {
    await refresh();
  } catch (e) {
    if (user) {
      $("main").replaceChildren(
        el("p", e.message, "form-error"),
        btn("다시 불러오기", () => enter(session)),
      );
    }
  }
}
function go(key) {
  page = key;
  render();
  $("main").focus();
}
$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const result = await api("login", Object.fromEntries(new FormData(form)));
    form.reset();
    await enter(result);
  } catch (e) {
    $("login-error").textContent = e.message;
  } finally {
    button.disabled = false;
  }
});
$("logout").addEventListener("click", async () => {
  try {
    await api("logout", {});
    signedOut();
  } catch (e) {
    flash(e.message);
  }
});
$("dismiss").addEventListener("click", () => $("editor").close());
function panel(title) {
  const box = el("section", null, "panel");
  const head = el("div", null, "section-head");
  const heading = el("h2", title);
  head.append(heading);
  box.append(head);
  return { box, head };
}
function table(names, items, cell, actions) {
  if (!items.length) return el("p", "표시할 기록이 없습니다.", "empty");
  const outer = el("div", null, "table-scroll");
  outer.tabIndex = 0;
  outer.setAttribute("role", "region");
  outer.setAttribute("aria-label", names.join(", ") + " 목록");
  const t = el("table"),
    head = t.createTHead().insertRow(),
    body = t.createTBody();
  for (const name of [...names, ...(actions ? ["작업"] : [])]) {
    const h = el("th", name);
    h.scope = "col";
    head.append(h);
  }
  for (const row of items) {
    const tr = body.insertRow();
    for (const [index, val] of cell(row).entries()) {
      const td = tr.insertCell();
      td.dataset.label = names[index];
      td.textContent = val;
    }
    if (actions) {
      const td = tr.insertCell();
      td.className = "table-actions";
      const wrap = el("div", null, "actions");
      actions(wrap, row);
      td.append(wrap);
    }
  }
  outer.append(t);
  return outer;
}
function selectFilter(label, choices, value, onChange, all = "전체") {
  const item = el("label", label),
    sel = el("select");
  if (all) sel.add(new Option(all, ""));
  for (const [v, text] of choices) sel.add(new Option(text, String(v)));
  sel.value = value || "";
  sel.addEventListener("change", () => onChange(sel.value));
  item.append(sel);
  return item;
}
function picker(key) {
  return rows(key).map((r) => [r.id, describe(key, r)]);
}
function inputLabel(type, label, value, onChange) {
  const l = el("label", label),
    input = el("input");
  input.type = type;
  input.value = value || "";
  input.addEventListener("change", () => onChange(input.value));
  l.append(input);
  return l;
}
function writable(key) {
  return Boolean(catalog[key][1]) && (admin() || teacherWrites.has(key));
}
function allowedFields(key, list) {
  return list
    .split(" ")
    .filter(
      (k) => k && (admin() || !["monthly_fee", "guardian_phone"].includes(k)),
    );
}
function coversPeriod(enrollment, when) {
  // YYYY-MM means any day in that month. YYYY-MM-DD means that particular day.
  return Boolean(when) && enrollment.start_date.slice(0, when.length) <= when &&
    (!enrollment.end_date || enrollment.end_date.slice(0, when.length) >= when);
}
function enrolled(session, enrollment) {
  if (!session || !enrollment) return false;
  if (
    session.kind === "regular" &&
    session.class_id === enrollment.class_id &&
    coversPeriod(enrollment, session.date)
  )
    return true;
  return rows("makeups").some(
    (m) =>
      m.status === "confirmed" &&
      m.session_id === session.id &&
      lookup("absences", m.absence_id)?.enrollment_id === enrollment.id,
  );
}
function sessionStudents(session) {
  const abs = new Set(
    rows("absences")
      .filter((a) => a.session_id === session.id)
      .map((a) => a.enrollment_id),
  );
  return rows("enrollments").filter(
    (e) => enrolled(session, e) && !abs.has(e.id),
  );
}
function section(key) {
  const [name, , fields, columns] = catalog[key],
    cols = allowedFields(key, columns || fields);
  const { box, head } = panel(name);
  if (writable(key)) head.append(btn(name + " 추가", () => edit(key)));
  const f = filters[key] || {},
    controls = el("div", null, "filters");
  const change = (k, v) => {
    filters[key] = { ...f, [k]: v };
    render();
  };
  let items = rows(key).slice();
  if (
    ["invoices", "payments", "sessions", "progress", "attendance"].includes(key)
  ) {
    controls.append(
      inputLabel("month", "조회 월", f.month, (v) => change("month", v)),
    );
    if (f.month)
      items = items.filter((r) =>
        String(
          r.month || r.date || lookup("sessions", r.session_id)?.date || "",
        ).startsWith(f.month),
      );
  }
  if (key === "students") {
    controls.append(
      inputLabel("search", "이름 또는 학년", f.query, (v) =>
        change("query", v.trim()),
      ),
    );
    if (f.query)
      items = items.filter((r) =>
        [r.name, r.grade].some((v) => String(v).includes(f.query)),
      );
  }
  if (key === "invoices") {
    controls.append(
      selectFilter(
        "수납 상태",
        ["unpaid", "partial", "paid"].map((v) => [v, statuses[v]]),
        f.status,
        (v) => change("status", v),
      ),
    );
    if (f.status) items = items.filter((r) => r.status === f.status);
  }
  if (
    ["enrollments", "invoices", "progress", "attendance", "absences"].includes(
      key,
    )
  ) {
    controls.append(
      selectFilter("학생", picker("students"), f.student, (v) =>
        change("student", v),
      ),
    );
    if (f.student)
      items = items.filter(
        (r) =>
          String(
            r.student_id || lookup("enrollments", r.enrollment_id)?.student_id,
          ) === f.student,
      );
  }
  if (controls.childNodes.length) box.append(controls);
  if (
    [
      "sessions",
      "progress",
      "payments",
      "history",
      "notices",
      "invoices",
    ].includes(key)
  )
    items.sort(
      (a, b) =>
        String(b.date || b.month || b.created_at || "").localeCompare(
          String(a.date || a.month || a.created_at || ""),
        ) || b.id - a.id,
    );
  const canAct = writable(key) || (key === "absences" && admin());
  box.append(
    table(
      cols.map((c) => labels[c]),
      items,
      (r) => cols.map((c) => shown(r, c)),
      canAct
        ? (wrap, r) => {
            if (key === "payments")
              return wrap.append(
                btn(
                  "수납 정정",
                  () => edit("payment_adjustments", null, { payment_id: r.id }),
                  "quiet",
                ),
              );
            if (key === "payment_adjustments")
              return wrap.append(el("span", "정정 완료", "muted"));
            if (key === "absences") {
              if (admin())
                wrap.append(btn("보강 후보", () => recommend(r), "quiet"));
              wrap.append(btn("접수 보완", () => edit(key, r), "quiet"));
              return;
            }
            wrap.append(btn("수정", () => edit(key, r), "quiet"));
            if (key === "enrollments" && r.end_date) {
              wrap.append(btn("재등록", () => edit(key, null, {
                student_id: r.student_id, class_id: r.class_id,
                monthly_fee: r.monthly_fee, start_date: "",
              }), "quiet"));
            }
            if (key === "invoices" && r.balance > 0)
              wrap.append(
                btn(
                  "수납 등록",
                  () =>
                    edit("payments", null, {
                      invoice_id: r.id,
                      amount: r.balance,
                    }),
                  "quiet",
                ),
              );
            if (key === "notices") {
              if (r.status === "draft")
                wrap.append(btn("승인", () => noticeAction(r, true), "quiet"));
              else if (r.status === "approved")
                wrap.append(btn("철회", () => noticeAction(r, false), "quiet"));
            }
          }
        : null,
    ),
  );
  return box;
}
function sessionList(items) {
  return table(
    ["시간", "수업", "구분", "교사", "교실", "배정 / 정원"],
    items.sort((a, b) => a.start.localeCompare(b.start)),
    (s) => [
      s.start + "–" + s.end,
      shown(s, "class_id"),
      shown(s, "kind"),
      shown(s, "teacher_id"),
      shown(s, "room_id"),
      sessionStudents(s).length + " / " + s.capacity,
    ],
    (wrap, s) => {
      wrap.append(
        btn(
          "출결 입력",
          () => edit("attendance", null, { session_id: s.id }),
          "quiet",
        ),
      );
      if (admin())
        wrap.append(btn("회차 수정", () => edit("sessions", s), "quiet"));
    },
  );
}
function dashboard(main) {
  const day = today(),
    sessions = rows("sessions").filter((r) => r.date === day);
  const missing = sessions.reduce(
    (sum, s) =>
      sum +
      sessionStudents(s).filter(
        (e) =>
          !rows("attendance").some(
            (a) => a.enrollment_id === e.id && a.session_id === s.id,
          ),
      ).length,
    0,
  );
  const active = new Set(
    rows("makeups")
      .filter((m) => m.status === "confirmed")
      .map((m) => m.absence_id),
  );
  const awaiting = rows("absences").filter((a) => !active.has(a.id));
  const metrics = el("div", null, "metrics");
  const values = [
    ["오늘 수업", sessions.length + "회"],
    ["출결 미입력", missing + "건"],
    ["보강 미배정", awaiting.length + "건"],
  ];
  if (admin())
    values.push([
      "미납 잔액",
      money(rows("invoices").reduce((sum, r) => sum + r.balance, 0)),
    ]);
  for (const [label, value] of values) {
    const tile = el("div", null, "metric");
    tile.append(el("span", label), el("strong", value));
    metrics.append(tile);
  }
  main.append(metrics);
  const dayPanel = panel("오늘 수업");
  dayPanel.head.append(btn("달력 보기", () => go("calendar"), "quiet"));
  dayPanel.box.append(sessionList(sessions));
  main.append(dayPanel.box);
  const need = panel("보강 대기");
  need.box.append(
    table(
      ["학생·수강", "결석 회차", "가능 시간"],
      awaiting,
      (r) =>
        ["enrollment_id", "session_id", "availability"].map((k) => shown(r, k)),
      admin()
        ? (wrap, r) =>
            wrap.append(btn("후보 보기", () => recommend(r), "quiet"))
        : null,
    ),
  );
  main.append(need.box);
  if (admin()) {
    const outstanding = rows("invoices").filter((r) => r.balance > 0);
    const fees = panel("수납 확인");
    fees.box.append(
      table(
        ["청구월", "학생·수강", "잔액"],
        outstanding,
        (r) => [r.month, shown(r, "enrollment_id"), money(r.balance)],
        (wrap, r) =>
          wrap.append(
            btn(
              "수납 등록",
              () =>
                edit("payments", null, { invoice_id: r.id, amount: r.balance }),
              "quiet",
            ),
          ),
      ),
    );
    main.append(fees.box);
  }
}
function calendar(main) {
  const f = filters.calendar || {},
    controls = el("div", null, "filters");
  const reset = (key, value) => {
    filters.calendar = { ...f, [key]: value };
    render();
  };
  controls.append(
    inputLabel("month", "표시 월", calendarMonth, (v) => {
      if (v) {
        calendarMonth = v;
        selectedDay = v + "-01";
        render();
      }
    }),
  );
  for (const [k, name] of [
    ["teachers", "교사"],
    ["rooms", "교실"],
    ["students", "학생"],
  ])
    controls.append(selectFilter(name, picker(k), f[k], (v) => reset(k, v)));
  const monthly = rows("sessions").filter(
    (s) =>
      s.date.startsWith(calendarMonth) &&
      (!f.teachers || String(s.teacher_id) === f.teachers) &&
      (!f.rooms || String(s.room_id) === f.rooms) &&
      (!f.students ||
        sessionStudents(s).some((e) => String(e.student_id) === f.students)),
  );
  const notices = rows("notices").filter(
    (n) => n.status === "approved" && n.date.startsWith(calendarMonth),
  );
  const p = panel(calendarMonth.replace("-", "년 ") + "월");
  p.box.append(controls);
  const days = el("div", null, "calendar");
  for (const d of "일월화수목금토") days.append(el("span", d, "weekday"));
  const [year, month] = calendarMonth.split("-").map(Number);
  const offset = new Date(Date.UTC(year, month - 1, 1)).getUTCDay(),
    count = new Date(Date.UTC(year, month, 0)).getUTCDate();
  for (let i = 0; i < offset; i++) days.append(el("span"));
  for (let i = 1; i <= count; i++) {
    const date = calendarMonth + "-" + String(i).padStart(2, "0");
    const sessions = monthly.filter((s) => s.date === date),
      announcements = notices.filter((n) => n.date === date);
    const b = btn(
      String(i),
      () => {
        selectedDay = date;
        render();
        document.querySelector(".day[aria-pressed=true]")?.focus();
      },
      "day" + (date === today() ? " today" : ""),
    );
    b.setAttribute(
      "aria-label",
      date +
        " 수업 " +
        sessions.length +
        "회, 공개 안내 " +
        announcements.length +
        "건",
    );
    b.setAttribute("aria-pressed", String(date === selectedDay));
    if (sessions.length) b.append(el("small", "수업 " + sessions.length));
    if (announcements.length)
      b.append(el("small", "안내 " + announcements.length));
    days.append(b);
  }
  p.box.append(days);
  main.append(p.box);
  const detail = panel(selectedDay + " 일정");
  if (admin())
    detail.head.append(
      btn("회차 추가", () => edit("sessions", null, { date: selectedDay })),
    );
  detail.box.append(sessionList(monthly.filter((s) => s.date === selectedDay)));
  for (const n of notices.filter((r) => r.date === selectedDay))
    detail.box.append(
      el(
        "p",
        shown(n, "kind") + " " + [n.start, n.end].filter(Boolean).join("–"),
        "muted",
      ),
    );
  main.append(detail.box);
}
function render() {
  if (!user) return;
  for (const button of $("navigation").children) {
    if (button.dataset.page === page)
      button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  const main = $("main");
  main.replaceChildren();
  const top = el("div", null, "title-row");
  top.append(el("h1", pages[page][0]));
  if (page === "dashboard")
    top.append(el("span", today() + " · 한국 시간", "muted"));
  if (page === "public") {
    const links = el("div", null, "actions");
    links.append(link("공개 안내 보기", "/public/"));
    if (state.demo && admin())
      links.append(link("홈페이지 미리보기", "/preview/#academy-calendar"));
    top.append(links);
  }
  main.append(top);
  if (page === "dashboard") return dashboard(main);
  if (page === "calendar") return calendar(main);
  for (const key of pages[page][1]) main.append(section(key));
}
function openDialog(title) {
  $("editor-title").textContent = title;
  const area = $("editor-body");
  area.replaceChildren();
  if (!$("editor").open) $("editor").showModal();
  return area;
}
function actionForm(title, submitLabel, operation) {
  const area = openDialog(title),
    form = el("form"),
    fields = el("div", null, "fields"),
    err = el("p", null, "form-error");
  err.setAttribute("role", "alert");
  const submit = el("button", submitLabel);
  submit.type = "submit";
  form.append(fields, err, submit);
  area.append(form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    err.textContent = "";
    try {
      await operation(new FormData(form));
      try {
        await refresh();
        flash("저장했습니다.");
      } catch (e) {
        if (user) {
          render();
          const notice = el(
            "p",
            "저장되었습니다. 최신 기록을 다시 불러오세요.",
            "form-error",
          );
          notice.append(
            btn(
              "다시 불러오기",
              () => refresh().catch((x) => flash(x.message)),
              "quiet",
            ),
          );
          $("main").prepend(notice);
        }
      } finally {
        if (form.isConnected && $("editor").open) $("editor").close();
      }
    } catch (e) {
      err.textContent = e.message;
    } finally {
      submit.disabled = false;
    }
  });
  return { form, fields };
}
function checkbox(text, key) {
  const l = el("label", null, "check"),
    i = el("input");
  i.type = "checkbox";
  i.name = key;
  i.required = true;
  l.append(i, document.createTextNode(text));
  return l;
}
function optionValues(key, field) {
  if (field === "kind")
    return key === "notices"
      ? ["thinking", "math", "reading", "consultation", "holiday"]
      : ["regular", "extra"];
  if (field === "status" && key === "attendance")
    return ["present", "late", "absent"];
  return null;
}
function fieldInput(key, field, value) {
  const label = el("label", labels[field]),
    choices = optionValues(key, field);
  let input;
  if (references[field] || choices) {
    input = el("select");
    input.add(new Option("선택하세요", ""));
    const options = choices
      ? choices.map((v) => [v, displayStatus(v)])
      : picker(references[field]);
    for (const [v, name] of options) input.add(new Option(name, String(v)));
  } else if (["achievement", "homework", "next_plan"].includes(field)) {
    input = el("textarea");
  } else {
    input = el("input");
    input.type =
      {
        guardian_phone: "tel",
        start_date: "date",
        end_date: "date",
        date: "date",
        month: "month",
        start: "time",
        end: "time",
        amount: "number",
        capacity: "number",
        monthly_fee: "number",
      }[field] || "text";
    if (input.type === "number") {
      input.min =
        field === "capacity" || (key === "payments" && field === "amount")
          ? "1"
          : "0";
      input.step = "1";
    }
  }
  input.name = field;
  input.required = ![
    "guardian_phone",
    "end_date",
    "achievement",
    "homework",
    "next_plan",
  ].includes(field);
  const defaults = {
    start_date: today(),
    date: today(),
    month: today().slice(0, 7),
    status: "present",
    kind: key === "notices" ? "thinking" : "regular",
  };
  input.value = value ?? defaults[field] ?? "";
  label.append(input);
  return label;
}
function slotList(existing) {
  const field = el("fieldset"),
    list = el("div", null, "fields");
  field.append(el("legend", "보강 가능 시간"), list);
  const add = (s = {}) => {
    const group = el("div", null, "slot");
    for (const [k, type] of [
      ["date", "date"],
      ["start", "time"],
      ["end", "time"],
    ]) {
      const l = el("label", labels[k]),
        i = el("input");
      i.type = type;
      i.dataset.slot = k;
      i.required = true;
      i.value = s[k] || "";
      l.append(i);
      group.append(l);
    }
    group.append(btn("시간 삭제", () => group.remove(), "quiet"));
    list.append(group);
  };
  field.append(btn("가능 시간 추가", () => add(), "quiet"));
  for (const s of existing || []) add(s);
  return field;
}
function edit(key, row, initial = {}) {
  const [name, action, fields] = catalog[key];
  const values = { ...(row || {}), ...initial };
  if (key === "absences" && row)
    values.channel = (row.channels || []).at(-1) || "";
  let form,
    priorBody = "",
    requestKey = "";
  const view = actionForm(
    key === "enrollments" && initial.student_id ? "같은 반 재등록" : name + (row ? " 수정" : " 추가"),
    "저장",
    async (fd) => {
      const payload = Object.fromEntries(fd);
      for (const k of Object.keys(payload))
        if (references[k] || ["amount", "capacity", "monthly_fee"].includes(k))
          payload[k] = Number(payload[k]);
      if (row && action.endsWith(".save")) payload.id = row.id;
      if (key === "absences")
        payload.availability = Array.from(form.querySelectorAll(".slot"), (g) =>
          Object.fromEntries(
            Array.from(g.querySelectorAll("input"), (i) => [
              i.dataset.slot,
              i.value,
            ]),
          ),
        );
      if (key === "notices" && payload.kind === "holiday") {
        payload.start = "";
        payload.end = "";
      }
      if (key === "absences" && row) payload.replace_availability = true;
      const tracked = ["payment.add", "payment.adjust"].includes(action);
      if (tracked) {
        const nextBody = JSON.stringify(payload);
        if (priorBody !== nextBody || !requestKey)
          requestKey = crypto.randomUUID();
        priorBody = nextBody;
      }
      try {
        await api("action", { action, data: payload }, requestKey);
      } catch (e) {
        if (!e.network) requestKey = "";
        throw e;
      }
    },
  );
  form = view.form;
  for (const field of allowedFields(key, fields)) {
    if (field === "availability")
      view.fields.append(slotList(values.availability));
    else view.fields.append(fieldInput(key, field, values[field]));
  }
  if (key === "enrollments" && !row) {
    view.fields.append(el("p", "같은 반에 복귀할 때는 이전 수강을 그대로 두고 새 수강 기간을 입력하세요. 첫날과 마지막 날 모두 수강일입니다.", "muted"));
  }
  if (key === "invoices" || key === "progress") {
    const billing = key === "invoices";
    const period = billing ? form.elements.month : form.elements.date;
    const select = form.elements.enrollment_id;
    const hint = el("p", "", "muted");
    hint.setAttribute("role", "status");
    view.fields.append(hint);
    const sync = () => {
      const prior = select.value;
      select.replaceChildren(new Option("선택하세요", ""));
      const billed = new Set();
      if (billing) {
        for (const invoice of rows("invoices")) {
          if (invoice.id === row?.id || invoice.month !== period.value) continue;
          const owner = lookup("enrollments", invoice.enrollment_id);
          if (owner) billed.add(owner.student_id + "/" + owner.class_id);
        }
      }
      for (const e of rows("enrollments")) {
        if (!coversPeriod(e, period.value)) continue;
        const taken = billed.has(e.student_id + "/" + e.class_id);
        const label = describe("enrollments", e) + (taken ? " · 이미 청구됨" : "");
        const option = new Option(label, String(e.id));
        option.disabled = taken;
        select.add(option);
        if (!taken && prior === option.value) select.value = prior;
      }
      if (billing && prior && !select.value) form.elements.amount.value = "";
      hint.textContent = select.options.length === 1
        ? "선택한 기간에 해당하는 수강이 없습니다."
        : billing ? "같은 학생과 반은 한 달에 한 번 청구합니다. 월중 재등록 시 청구액을 확인하세요." : "";
    };
    period.addEventListener("change", sync);
    if (billing && !row) {
      select.addEventListener("change", () => {
        form.elements.amount.value = lookup("enrollments", select.value)?.monthly_fee ?? "";
      });
    }
    sync();
  }
  if (key === "notices") {
    const sync = () => {
      const holiday = form.elements.kind.value === "holiday";
      for (const k of ["start", "end"]) {
        const input = form.elements[k];
        input.disabled = holiday;
        input.required = !holiday;
        input.parentElement.hidden = holiday;
      }
    };
    form.elements.kind.addEventListener("change", sync);
    sync();
    view.fields.append(
      el(
        "p",
        "저장한 안내는 초안이 됩니다. 내용을 검토한 후 공개를 승인하세요.",
        "muted",
      ),
    );
  }
  if (["attendance", "absences"].includes(key)) {
    const enroll = form.elements.enrollment_id,
      session = form.elements.session_id;
    const sync = () => {
      const old = enroll.value,
        s = lookup("sessions", session.value);
      enroll.replaceChildren(new Option("선택하세요", ""));
      const actual = rows("enrollments").filter(
        (e) =>
          s &&
          enrolled(s, e) &&
          (key !== "absences" ||
            (s.kind === "regular" && s.class_id === e.class_id)),
      );
      for (const e of actual)
        enroll.add(new Option(describe("enrollments", e), String(e.id)));
      enroll.value = old;
    };
    session.addEventListener("change", sync);
    sync();
    if (row) {
      for (const [input, value] of [
        [enroll, row.enrollment_id],
        [session, row.session_id],
      ]) {
        for (const option of input.options)
          option.disabled = option.value !== String(value);
        input.value = String(value);
      }
    }
  }
  const first = form.querySelector("select,input,textarea");
  first?.focus();
}
function noticeAction(row, approve) {
  const op = approve ? "승인" : "철회";
  const { kind, date, start, end } = row;
  const { fields } = actionForm("공개 안내 " + op, op, async () =>
    api("action", {
      action: approve ? "notice.approve" : "notice.withdraw",
      data: approve
        ? { id: row.id, reviewed: true, schedule: { kind, date, start, end } }
        : { id: row.id },
    }),
  );
  fields.append(
    el(
      "p",
      [
        shown(row, "kind"),
        row.date,
        [row.start, row.end].filter(Boolean).join("–"),
      ]
        .filter(Boolean)
        .join(" · "),
    ),
  );
  if (approve) fields.append(checkbox("공개 내용을 검토했습니다", "reviewed"));
}
function cancelMakeup(absence, current) {
  const { fields } = actionForm("보강 배정 취소", "배정 취소", () =>
    api("action", {
      action: "makeup.cancel",
      data: { absence_id: absence.id, replaces: current.id },
    }),
  );
  fields.append(
    el("p", describe("absences", absence)),
    checkbox("보강 배정 취소를 확인했습니다", "acknowledged"),
  );
}
function confirmMakeup(absence, candidate) {
  const slot = lookup("sessions", candidate.session_id);
  if (!slot) {
    openDialog("보강 후보").append(el("p", "새 회차가 있습니다. 새로 고침 후 다시 확인해 주세요."));
    return;
  }
  const { class_id, teacher_id, room_id, kind, date, start, end } = slot;
  const { fields } = actionForm("보강 확정·변경", "보강 확정", () =>
    api("action", {
      action: "makeup.confirm",
      data: {
        absence_id: absence.id,
        session_id: candidate.session_id,
        schedule: { class_id, teacher_id, room_id, kind, date, start, end },
        replaces: candidate.replaces,
        family_consent: true,
        staff_confirmed: true,
      },
    }),
  );
  fields.append(
    el(
      "p",
      describe("enrollments", lookup("enrollments", absence.enrollment_id)),
    ),
    el(
      "p",
      [date + " " + start + "–" + end, shown(slot, "class_id"), shown(slot, "teacher_id"),
       shown(slot, "room_id"), shown(candidate, "availabilityFlag")].join(" · "),
    ),
    checkbox("가족의 해당 일정 동의를 확인했습니다", "family_consent"),
    checkbox("담당자가 배정을 확인했습니다", "staff_confirmed"),
  );
}
async function recommend(absence) {
  const area = openDialog("보강 후보");
  area.append(el("p", "가능한 회차를 조회하고 있습니다.", "muted"));
  const token = String(absence.id);
  area.dataset.absence = token;
  try {
    const result = await api("action", {
      action: "makeup.recommend",
      data: { absence_id: absence.id },
    });
    if (
      !$("editor").open ||
      area.dataset.absence !== token ||
      $("editor-title").textContent !== "보강 후보"
    )
      return;
    area.replaceChildren(el("p", describe("absences", absence), "muted"));
    area.append(el("p", "정규 빈자리를 먼저 표시합니다. 후보를 보는 동안에는 좌석이 예약되지 않습니다.", "muted"));
    const current = rows("makeups").find(
      (r) => r.absence_id === absence.id && r.status === "confirmed",
    );
    if (current) {
      const p = el("p", "현재 배정 · " + shown(current, "session_id"));
      p.append(btn("배정 취소", () => cancelMakeup(absence, current), "quiet"));
      area.append(p);
    }
    area.append(
      table(
        ["가능 회차", "구분", "가족 일정", "잔여석"],
        result.candidates || [],
        (r) => [
          shown(r, "session_id"),
          shown(r, "kind"),
          displayStatus(r.availability),
          r.remaining,
        ],
        (wrap, r) => {
          if (r.availability === "check") {
            wrap.append(
              btn("가능 시간 입력", () => edit("absences", absence), "quiet"),
            );
          } else {
            wrap.append(
              btn(
                current ? "변경" : "선택",
                () =>
                  confirmMakeup(absence, {
                    ...r,
                    replaces: current?.id,
                    availabilityFlag: r.availability,
                  }),
                "quiet",
              ),
            );
          }
        },
      ),
    );
  } catch (e) {
    if ($("editor").open)
      area.replaceChildren(el("p", e.message, "form-error"));
  }
}
api("session")
  .then(enter)
  .catch((e) => {
    signedOut();
    if (!navigator.onLine) $("login-error").textContent = e.message;
  });
