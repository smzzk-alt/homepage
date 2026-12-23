(() => {
  "use strict";
  const root = document.getElementById("academy-calendar");
  if (!root) return;

  const kinds = new Map([
    ["thinking", "사고력수학 수업 안내"],
    ["math", "교과수학 수업 안내"],
    ["reading", "독서문해력 수업 안내"],
    ["consultation", "학부모 상담 안내"],
    ["holiday", "휴원 안내"],
  ]);
  const recordKeys = ["kind", "date", "start", "end"];
  const timePattern = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
  const weekdays = ["일", "월", "화", "수", "목", "금", "토"];

  function validRecord(row) {
    if (!row || typeof row !== "object" || Object.keys(row).length !== recordKeys.length ||
        !recordKeys.every(key => typeof row[key] === "string") || !kinds.has(row.kind)) return false;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(row.date)) return false;
    const parsed = new Date(row.date + "T00:00:00Z");
    if (!Number.isFinite(parsed.valueOf()) || parsed.toISOString().slice(0, 10) !== row.date) return false;
    return row.kind === "holiday"
      ? row.start === "" && row.end === ""
      : timePattern.test(row.start) && timePattern.test(row.end) && row.start < row.end;
  }

  function node(tag, text, cls) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (cls) element.className = cls;
    return element;
  }

  function sourceURL() {
    const value = (root.dataset.noticeSource || "").trim();
    const localRoute = /^\/(?:public|preview)(?:\/|$)/.test(location.pathname);
    if (!value && !localRoute) return null;
    const url = new URL(value || "/api/public/notices", location.href);
    if (url.username || url.password || url.hash) return null;
    const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    if (url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) return null;
    return url;
  }

  const standalone = Boolean(root.querySelector("h1"));
  const wrapper = node("div", undefined, "an-wrap");
  const header = node("div", undefined, "an-header");
  header.append(node(standalone ? "h1" : "h2", "학원 일정", "an-heading"));
  const badge = node("strong", "가상 데이터 · 공개 화면 예시", "an-demo");
  badge.hidden = true;
  header.append(badge);
  const filterLabel = node("label", "일정 유형", "an-filter");
  const filter = node("select");
  filter.add(new Option("전체 일정", ""));
  for (const [key, title] of kinds) filter.add(new Option(title, key));
  filterLabel.append(filter);
  const toolbar = node("div", undefined, "an-toolbar");
  const count = node("span", undefined, "an-count");
  count.setAttribute("role", "status");
  toolbar.append(count, filterLabel);
  const list = node("div", undefined, "an-list");
  const info = node("div", undefined, "an-programs");
  const programText = node("div");
  programText.append(node("h3", "수업 안내"), node("p", "사고력수학 · 교과수학 · 독서문해력"));
  const contact = node("a", "수업·일정 문의 010-3594-7222", "an-contact");
  contact.href = "tel:01035947222";
  info.append(programText, contact);
  wrapper.append(header, toolbar, list, info);
  root.replaceChildren(wrapper);

  let records = [];
  let emptyText = "공개된 일정이 없습니다.";
  function render() {
    if (!standalone) root.hidden = !records.length && !urlUnavailable;
    const matching = records.filter(row => !filter.value || filter.value === row.kind);
    count.textContent = "공개 일정 " + matching.length + "건";
    filter.disabled = records.length === 0;
    list.replaceChildren();
    if (!matching.length) {
      list.append(node("p", records.length ? "이 유형으로 등록된 일정이 없습니다." : emptyText, "an-empty"));
      return;
    }
    let previousMonth = "";
    let group;
    for (const row of matching) {
      const month = row.date.slice(0, 7);
      if (month !== previousMonth) {
        const heading = node("h3", month.slice(0, 4) + "년 " + Number(month.slice(5)) + "월", "an-month");
        group = node("ul", undefined, "an-days");
        list.append(heading, group);
        previousMonth = month;
      }
      const day = node("time", undefined, "an-date");
      day.dateTime = row.date;
      day.append(node("strong", row.date.slice(8)), node("span", weekdays[new Date(row.date + "T00:00:00Z").getUTCDay()] + "요일"));
      const item = node("li", undefined, "an-event");
      item.dataset.kind = row.kind;
      item.append(day, node("span", kinds.get(row.kind), "an-name"));
      if (row.kind !== "holiday") item.append(node("span", row.start + " – " + row.end, "an-hours"));
      group.append(item);
    }
  }
  filter.addEventListener("change", render);
  let urlUnavailable = false;
  async function load() {
    let url;
    try {
      url = sourceURL();
      if (!url) { render(); return; }
      count.textContent = "일정을 불러오는 중입니다.";
      filter.disabled = true;
      const response = await fetch(url, {credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store", headers: {Accept: "application/json"}});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!data || typeof data.demo !== "boolean" || !Array.isArray(data.notices)) throw new Error();
      records = data.notices.filter(validRecord).sort((a, b) => a.date.localeCompare(b.date) || a.start.localeCompare(b.start) || a.kind.localeCompare(b.kind));
      badge.hidden = !data.demo;
    } catch {
      urlUnavailable = true;
      emptyText = "일정을 불러오지 못했습니다. 수업 일정은 학원으로 문의해 주세요.";
    }
    render();
  }
  load();
})();
