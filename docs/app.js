'use strict';

(() => {
  const academy = window.ACADEMY;
  if (!academy) return;
  const { grades } = academy;
  const programs = new Map(academy.programs.map(item => [item.id, item]));
  const byId = id => document.getElementById(id);
  const make = (tag, className = '', text = '') => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
  };
  const secureUrl = value => {
    if (!value) return null;
    try {
      const url = new URL(value);
      return url.protocol === 'https:' ? url : null;
    } catch {
      return null;
    }
  };

  for (const [selector, href] of [
    ['[data-phone]', academy.phoneHref], ['[data-blog]', academy.blog], ['[data-map]', academy.map],
  ]) {
    document.querySelectorAll(selector).forEach(item => { item.href = href; });
  }
  for (const [selector, value] of [
    ['[data-phone-text]', academy.phone], ['[data-address]', academy.address],
    ['[data-registration]', academy.registration], ['[data-academy-name]', academy.name],
  ]) {
    document.querySelectorAll(selector).forEach(item => { item.textContent = value; });
  }

  const grid = byId('program-grid');
  const gradeButtons = [...document.querySelectorAll('[data-filter]')];
  const courseButtons = [...document.querySelectorAll('[data-course-filter]')];
  const shortcuts = [...document.querySelectorAll('[data-program]')];
  const recruitmentList = byId('recruitment-list');
  let programStatus = byId('program-status');
  if (!programStatus && grid) {
    programStatus = make('p', 'program-status muted');
    programStatus.id = 'program-status';
    grid.before(programStatus);
  }
  programStatus?.setAttribute('aria-live', 'polite');
  programStatus?.setAttribute('aria-atomic', 'true');

  const normalizeGrade = value => Object.prototype.hasOwnProperty.call(grades, value)
    ? value : Object.keys(grades).find(id => grades[id] === value) || 'all';
  const normalizeCourse = value => programs.has(value) ? value : 'all';
  let state = {};
  let consultationMessage = '';

  function readState() {
    const query = new URL(location.href).searchParams;
    const consult = programs.has(query.get('consult')) ? query.get('consult') : null;
    const consultGrade = normalizeGrade(query.get('consultGrade'));
    return {
      grade: normalizeGrade(query.get('grade')),
      course: normalizeCourse(query.get('course')),
      consult,
      consultGrade: consult && programs.get(consult).grades.includes(consultGrade) ? consultGrade : 'all',
    };
  }

  function buildUrl(next, fragment) {
    const url = new URL(location.href);
    const values = {
      grade: next.grade, course: next.course,
      consult: next.consult, consultGrade: next.consultGrade,
    };
    for (const [key, value] of Object.entries(values)) {
      if (value && value !== 'all') url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    if (fragment !== undefined) url.hash = fragment;
    return url;
  }

  function setState(next, fragment, navigate = false) {
    const url = buildUrl(next, fragment);
    if (url.href !== location.href) history.pushState(null, '', url);
    restoreState();
    if (!navigate || !fragment) return;
    const target = byId(fragment.replace(/^#/, ''));
    if (!target) return;
    target.scrollIntoView({ block: 'start' });
    const heading = target.querySelector('h2, h1') || target;
    if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }

  function onlyPlainClick(event) {
    return !event.defaultPrevented && event.button === 0
      && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
  }

  function ymdValid(value) {
    if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const date = new Date(value + 'T00:00:00Z');
    return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
  }

  function koreaDate() {
    const parts = new Intl.DateTimeFormat('en', {
      timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts();
    const part = type => parts.find(item => item.type === type).value;
    return part('year') + '-' + part('month') + '-' + part('day');
  }

  function classify(item, today) {
    if (item.archive) return 'archive';
    if (!ymdValid(item.openOn) || !ymdValid(item.closeOn) || item.openOn > item.closeOn) return null;
    if (today < item.openOn) return 'upcoming';
    return today > item.closeOn ? 'closed' : 'active';
  }

  function publicSchedule(program) {
    const today = koreaDate();
    const notices = academy.recruitment.filter(item =>
      item.programId === program.id && item.schedule && classify(item, today) === 'active'
      && (state.grade === 'all' || !item.grades?.length || item.grades.includes(state.grade)));
    return notices.length ? notices.map(item => item.schedule).join(' / ') : '현재 공개된 모집 시간표가 없어요. 전화로 문의해 주세요.';
  }

  function showRecruitment() {
    if (!recruitmentList) return;
    const today = koreaDate();
    const items = academy.recruitment
      .map(item => ({ ...item, status: classify(item, today) }))
      .filter(item => item.status)
      .sort((a, b) => (b.publishedOn || b.openOn || '').localeCompare(a.publishedOn || a.openOn || ''));
    const current = items.filter(item => ['active', 'upcoming'].includes(item.status));
    const archived = items.filter(item => ['archive', 'closed'].includes(item.status));
    const labels = { active: '모집 중', upcoming: '모집 예정', closed: '모집 종료', archive: '지난 소식' };

    function notice(item) {
      const row = make('article', 'recruitment-card notice');
      row.setAttribute('data-motion-card', '');
      const label = make('span', 'recruitment-status', labels[item.status]);
      const title = make('strong', 'recruitment-title', item.title);
      const period = item.openOn && item.closeOn && item.status !== 'archive'
        ? item.openOn.replaceAll('-', '.') + ' ~ ' + item.closeOn.replaceAll('-', '.')
        : ymdValid(item.publishedOn) ? item.publishedOn.replaceAll('-', '.') : '';
      row.append(label, title);
      if (period) row.append(make('span', 'recruitment-dates', period));
      if (item.schedule && item.status !== 'archive') row.append(make('p', 'recruitment-schedule', item.schedule));
      const url = secureUrl(item.url);
      if (url) {
        const link = make('a', 'text-link', '자세히 보기 ↗');
        link.href = url.href;
        link.setAttribute('aria-label', item.title + ' 자세히 보기');
        row.append(link);
      }
      return row;
    }

    recruitmentList.replaceChildren();
    if (current.length) recruitmentList.append(...current.map(notice));
    else recruitmentList.append(make('p', 'recruitment-empty', '현재 게시된 모집 안내가 없어요. 수업 가능 여부는 전화로 문의해 주세요.'));
    if (archived.length) {
      const history = make('details', 'recruitment-archive');
      history.append(make('summary', '', '지난 소식 보기'), ...archived.map(notice));
      recruitmentList.append(history);
    }
  }

  function makeCard(program) {
    const article = make('article', 'program');
    article.id = 'program-' + program.id;
    const picture = make('div', 'program-image');
    const image = make('img');
    image.src = 'assets/' + program.image;
    image.alt = '';
    image.width = 560;
    image.height = 280;
    image.loading = 'lazy';
    picture.append(image);

    const body = make('div', 'program-body');
    const gradeLabels = program.audience || program.grades.map(id => grades[id]).join(' · ');
    body.append(make('p', 'small muted', gradeLabels), make('h3', '', program.name), make('p', '', program.desc));

    const detail = make('details', 'program-detail');
    detail.append(make('summary', '', '수업 자세히 보기'));
    const info = make('dl', 'program-detail-list');
    for (const [title, text] of [
      ['대상', gradeLabels], ['수업 목표', program.goal], ['진행 방식', program.method],
      ['활동 예시', program.example], ['모집 시간표', publicSchedule(program)],
    ]) {
      info.append(make('dt', '', title), make('dd', '', text));
    }
    detail.append(info);

    const consult = make('a', 'text-link', '이 수업 상담하기 →');
    const view = {
      ...state, consult: program.id,
      consultGrade: program.grades.includes(state.grade) ? state.grade : 'all',
    };
    consult.href = buildUrl(view, 'contact').href;
    consult.setAttribute('aria-label', program.name + ' 상담 안내');
    consult.addEventListener('click', event => {
      if (!onlyPlainClick(event)) return;
      event.preventDefault();
      setState(view, 'contact', true);
    });
    body.append(detail, consult);
    article.append(picture, body);
    return article;
  }

  function togglePressed(button, active) {
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  }

  function nextForShortcut(id) {
    const program = programs.get(id);
    return { course: id, grade: program?.grades.includes(state.grade) ? state.grade : 'all' };
  }

  function showPrograms() {
    gradeButtons.forEach(button => togglePressed(button, normalizeGrade(button.dataset.filter) === state.grade));
    courseButtons.forEach(button => togglePressed(button, normalizeCourse(button.dataset.courseFilter) === state.course));
    shortcuts.forEach(anchor => {
      if (!programs.has(anchor.dataset.program)) return;
      anchor.href = buildUrl(nextForShortcut(anchor.dataset.program), 'programs').href;
    });
    if (!grid) return;
    const matches = academy.programs.filter(program =>
      (state.grade === 'all' || program.grades.includes(state.grade))
      && (state.course === 'all' || program.id === state.course));
    grid.replaceChildren(...matches.map(makeCard));
    if (!matches.length) {
      const empty = make('div', 'program-empty');
      empty.append(make('p', '', '선택한 학년과 과목에 맞는 공개 수업이 없어요. 다른 학년이나 과목을 선택해 주세요.'));
      const reset = make('button', 'filter-reset', '전체 수업 보기');
      reset.type = 'button';
      reset.addEventListener('click', () => {
        setState({ grade: 'all', course: 'all' }, 'programs');
        (gradeButtons.find(item => normalizeGrade(item.dataset.filter) === 'all') || programStatus)?.focus();
      });
      empty.append(reset);
      grid.append(empty);
    }
    if (programStatus) {
      const filters = [state.grade === 'all' ? '전체 학년' : grades[state.grade], programs.get(state.course)?.name || '전체 과목'];
      programStatus.textContent = filters.join(' · ') + ' | 수업 ' + matches.length + '개';
    }
    grid.dispatchEvent(new CustomEvent('hana:programs-updated', { bubbles: true }));
  }

  function showConsultation() {
    const context = byId('consult-context');
    const copy = byId('consult-copy');
    const status = byId('consult-status');
    const request = byId('consult-request');
    const program = programs.get(state.consult);
    const grade = state.consultGrade === 'all' ? '' : grades[state.consultGrade];
    if (context) {
      context.textContent = program ? '선택한 수업: ' + [grade, program.name].filter(Boolean).join(' · ') : '';
      context.hidden = !program;
    }
    if (status) status.textContent = '';
    consultationMessage = program
      ? '안녕하세요. ' + (grade ? grade + ' ' : '') + program.name + ' 수업의 상담 가능 시간과 모집 여부를 알고 싶습니다.'
      : '';
    if (copy) copy.hidden = !consultationMessage;
    if (request) {
      const form = secureUrl(academy.consultationUrl);
      request.hidden = !form;
      if (form) {
        if (program) form.searchParams.set('course', program.id);
        if (grade) form.searchParams.set('grade', state.consultGrade);
        request.href = form.href;
      } else request.removeAttribute('href');
    }
  }

  async function handleCopy() {
    if (!consultationMessage) return;
    const status = byId('consult-status');
    try {
      await navigator.clipboard.writeText(consultationMessage);
      if (status) status.textContent = '상담 문구를 복사했어요.';
    } catch {
      // Keep the generic, non-personal prompt visible and selectable without clipboard permission.
      if (status) status.textContent = consultationMessage;
    }
  }

  function restoreState() {
    const previous = state;
    state = readState();
    if (state.course !== previous.course || state.grade !== previous.grade) showPrograms();
    showConsultation();
  }

  gradeButtons.forEach(button => button.addEventListener('click', () => {
    setState({ course: state.course, grade: normalizeGrade(button.dataset.filter) }, 'programs');
  }));
  courseButtons.forEach(button => button.addEventListener('click', () => {
    setState({ grade: state.grade, course: normalizeCourse(button.dataset.courseFilter) }, 'programs');
  }));
  shortcuts.forEach(anchor => anchor.addEventListener('click', event => {
    if (!programs.has(anchor.dataset.program) || !onlyPlainClick(event)) return;
    event.preventDefault();
    setState(nextForShortcut(anchor.dataset.program), 'programs', true);
  }));
  byId('consult-copy')?.addEventListener('click', handleCopy);
  window.addEventListener('popstate', restoreState);
  restoreState();
  showRecruitment();

  const mobileBar = document.querySelector('.mobile-contact');
  const intro = document.querySelector('.hero-actions');
  if (mobileBar && intro && 'IntersectionObserver' in window) {
    const visibility = new IntersectionObserver(([entry]) => {
      mobileBar.hidden = entry.isIntersecting;
    });
    visibility.observe(intro);
  }

  const posts = byId('posts');
  if (posts) {
    const cards = academy.posts.map(post => {
      const link = make('a', 'post');
      link.href = academy.blog + '/' + post.id;
      link.target = '_blank';
      link.rel = 'noopener';
      const metadata = make('div', 'post-meta');
      metadata.append(make('span', '', post.tag), make('span', '', post.date));
      link.append(metadata, make('h3', '', post.title), make('p', '', post.desc), make('span', 'post-arrow', '원문 읽기 ↗'));
      return link;
    });
    posts.replaceChildren(...cards);
  }

  const toggle = document.querySelector('.menu-toggle');
  const nav = byId('nav');
  if (nav && toggle) {
    const menu = open => {
      toggle.setAttribute('aria-expanded', String(open));
      nav.classList.toggle('open', open);
    };
    toggle.addEventListener('click', () => menu(toggle.getAttribute('aria-expanded') !== 'true'));
    nav.querySelectorAll('a').forEach(anchor => anchor.addEventListener('click', () => menu(false)));
    document.addEventListener('click', event => {
      if (!nav.contains(event.target) && !toggle.contains(event.target)) menu(false);
    });
    document.addEventListener('focusin', event => {
      if (!nav.contains(event.target) && !toggle.contains(event.target)) menu(false);
    });
    window.matchMedia('(max-width: 980px)').addEventListener('change', () => menu(false));
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && toggle.getAttribute('aria-expanded') === 'true') {
        menu(false);
        toggle.focus();
      }
    });
  }
})();
