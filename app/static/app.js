// 학원장부 화면. 서버 값은 모두 textContent로만 넣는다(innerHTML 금지 → XSS 차단).
// 세션 토큰은 탭을 닫으면 사라지는 sessionStorage에만 둔다.
const $ = id => document.getElementById(id);
const won = n => n.toLocaleString('ko-KR') + '원';
const ROLE = {owner: '원장', teacher: '강사', student: '학생'};
const MENU = {
  owner: [['dash', '대시보드'], ['check', '출결 체크'], ['pay', '수납 관리']],
  teacher: [['check', '출결 체크']],
  student: [['my', '내 학원생활']],
};
let me = null;

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) e.append(c instanceof Node ? c : String(c));
  return e;
}
const fmtTime = s => new Date(s).toLocaleString('ko-KR', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});
const fmtDate = s => new Date(s).toLocaleDateString('ko-KR', {year: 'numeric', month: 'long', day: 'numeric'});

function toast(msg, bad) {
  const t = $('toast');
  t.textContent = msg; t.className = 'toast' + (bad ? ' bad' : ''); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 2600);
}

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? 'POST' : 'GET',
    headers: {Authorization: 'Bearer ' + (sessionStorage.getItem('tok') || ''), 'Content-Type': 'application/json'},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401) { logout(true); throw new Error('다시 로그인해 주세요'); }
  if (!r.ok) {
    let d = '요청 실패 (' + r.status + ')';
    try { d = (await r.json()).detail || d; } catch (_) {}
    throw new Error(d);
  }
  return r.status === 204 ? null : r.json();
}

// ── 로그인·로그아웃
$('login-form').addEventListener('submit', async e => {
  e.preventDefault();
  $('login-msg').textContent = '';
  try {
    const r = await fetch('/auth/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({username: $('username').value.trim(), password: $('password').value})});
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || '로그인 실패');
    sessionStorage.setItem('tok', d.token);
    $('password').value = '';
    start();
  } catch (err) { $('login-msg').textContent = err.message; }
});

async function logout(silent) {
  if (!silent) { try { await api('/auth/logout', {}); } catch (_) {} }
  sessionStorage.removeItem('tok');
  me = null;
  $('app-view').hidden = true; $('login-view').hidden = false;
}
$('logout').addEventListener('click', () => logout(false));

async function start() {
  if (!sessionStorage.getItem('tok')) { $('login-view').hidden = false; return; }
  try { me = await api('/me'); } catch (_) { return; }
  $('login-view').hidden = true; $('app-view').hidden = false;
  $('tenant-name').textContent = me.tenant;
  $('user-name').textContent = me.name;
  $('role-chip').textContent = ROLE[me.role];
  $('today').textContent = new Date().toLocaleDateString('ko-KR', {month: 'long', day: 'numeric', weekday: 'long'});
  $('host').textContent = '응답 서버 ' + me.host;
  const nav = $('nav'); nav.replaceChildren();
  MENU[me.role].forEach(([id, label]) => nav.append(h('a', {href: '#' + id, 'data-v': id}, label)));
  go();
}
window.addEventListener('hashchange', () => { if (me) go(); });

async function go() {
  const items = MENU[me.role];
  const v = items.find(([id]) => '#' + id === location.hash) ? location.hash.slice(1) : items[0][0];
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('on', a.dataset.v === v));
  $('page-title').textContent = items.find(([id]) => id === v)[1];
  const c = $('content');
  c.replaceChildren(h('p', {class: 'muted'}, '불러오는 중…'));
  try { c.replaceChildren(await VIEWS[v]()); } catch (err) { c.replaceChildren(h('p', {class: 'error'}, err.message)); }
}

// ── 공통 조각
const kpi = (label, value, unit, tone) => h('div', {class: 'kpi ' + (tone || '')}, h('span', {}, label), h('b', {}, value), h('small', {}, unit));
const card = (title, sub, ...body) => h('section', {class: 'card'}, h('div', {class: 'head'}, h('h2', {}, title), h('span', {class: 'sub'}, sub || '')), ...body);
const avatar = name => h('span', {class: 'avatar'}, name.slice(0, 1));
const kindTag = k => h('span', {class: 'tag ' + k}, k === 'in' ? '등원' : '하원');
const empty = msg => h('p', {class: 'empty'}, msg);
const isToday = s => new Date(s).toDateString() === new Date().toDateString();

function feed(items, names) {
  if (!items.length) return empty('출결 기록이 없습니다');
  return h('ul', {class: 'feed'}, items.map(x => h('li', {},
    h('span', {class: 'dot ' + x.kind}), names ? h('b', {}, names[x.student_id] || '원생 ' + x.student_id) : null,
    kindTag(x.kind), h('time', {}, fmtTime(x.at)))));
}

// ── 화면들
const VIEWS = {
  async dash() {
    const [s, a, p] = await Promise.all([api('/students'), api('/attendance'), api('/payments')]);
    const names = Object.fromEntries(s.items.map(x => [x.id, x.name]));
    const due = s.items.filter(x => x.unpaid > 0);
    const paidMonth = p.items.filter(x => new Date(x.at).getMonth() === new Date().getMonth()).reduce((t, x) => t + x.amount, 0);
    const rows = [...s.items].sort((x, y) => y.unpaid - x.unpaid).map(x => h('tr', {},
      h('td', {}, avatar(x.name), x.name), h('td', {}, x.class),
      h('td', {class: 'r'}, x.unpaid > 0 ? won(x.unpaid) : '-'),
      h('td', {}, h('span', {class: 'badge ' + (x.unpaid > 0 ? 'due' : 'paid')}, x.unpaid > 0 ? '미납' : '완납'))));
    return h('div', {},
      h('div', {class: 'kpis'},
        kpi('전체 원생', s.items.length, '명'),
        kpi('미납 원생', due.length, '명', 'alert'),
        kpi('미납 합계', due.reduce((t, x) => t + x.unpaid, 0).toLocaleString('ko-KR'), '원', 'alert'),
        kpi('이번 달 수납', paidMonth.toLocaleString('ko-KR'), '원', 'ok')),
      h('div', {class: 'grid'},
        card('원생 · 수납 현황', '미납 원생 먼저',
          h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, '이름'), h('th', {}, '반'), h('th', {class: 'r'}, '미납액'), h('th', {}, '상태'))), h('tbody', {}, rows))),
        card('최근 출결', '최근 20건', feed(a.items, names))));
  },

  async check() {
    const [s, t] = await Promise.all([api('/students'), api('/attendance/today')]);
    const classes = [...new Set(s.items.map(x => x.class))];
    let filter = '전체';
    const grid = h('div', {class: 'checks'});
    const counts = h('div', {class: 'counts'});
    function draw() {
      const list = s.items.filter(x => filter === '전체' || x.class === filter);
      const st = id => (t.items[id] || {}).kind;
      counts.replaceChildren(
        h('span', {class: 'pill in'}, '등원 ' + s.items.filter(x => st(x.id) === 'in').length),
        h('span', {class: 'pill out'}, '하원 ' + s.items.filter(x => st(x.id) === 'out').length),
        h('span', {class: 'pill none'}, '미등원 ' + s.items.filter(x => !st(x.id)).length));
      grid.replaceChildren(...list.map(x => {
        const now = t.items[x.id];
        const state = now ? (now.kind === 'in' ? '등원 ' : '하원 ') + new Date(now.at).toLocaleTimeString('ko-KR', {hour: '2-digit', minute: '2-digit'}) : '미등원';
        const mark = async kind => {
          try {
            await api('/attendance', {student_id: x.id, kind});
            t.items[x.id] = {kind, at: new Date().toISOString()};
            toast(x.name + ' ' + (kind === 'in' ? '등원' : '하원') + ' 처리했습니다');
            draw();
          } catch (err) { toast(err.message, true); }
        };
        return h('div', {class: 'check ' + (now ? now.kind : 'none')},
          h('div', {class: 'who'}, avatar(x.name), h('div', {}, h('b', {}, x.name), h('small', {}, x.class))),
          h('span', {class: 'state'}, state),
          h('div', {class: 'btns'},
            h('button', {class: 'in', onclick: () => mark('in'), ...(now && now.kind === 'in' ? {disabled: ''} : {})}, '등원'),
            h('button', {class: 'out', onclick: () => mark('out'), ...(!now || now.kind === 'out' ? {disabled: ''} : {})}, '하원')));
      }));
    }
    const tabs = h('div', {class: 'tabs'}, ['전체', ...classes].map(c => h('button', {class: c === filter ? 'on' : '', onclick: e => {
      filter = c; tabs.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === e.target)); draw();
    }}, c)));
    draw();
    return h('div', {}, h('div', {class: 'toolbar'}, tabs, counts), grid);
  },

  async pay() {
    const [s, p] = await Promise.all([api('/students'), api('/payments')]);
    const names = Object.fromEntries(s.items.map(x => [x.id, x.name]));
    const due = s.items.filter(x => x.unpaid > 0).sort((x, y) => y.unpaid - x.unpaid);
    const rows = due.map(x => {
      const amt = h('input', {type: 'number', min: '1', max: String(x.unpaid), step: '1000', value: String(x.unpaid), class: 'amt'});
      const btn = h('button', {class: 'primary sm', onclick: async () => {
        const v = parseInt(amt.value, 10);
        if (!(v > 0 && v <= x.unpaid)) { toast('수납액은 1원 이상, 미납액 이하로 입력하세요', true); return; }
        if (!confirm(x.name + ' 학생 ' + won(v) + ' 수납 처리할까요?')) return;
        try {
          const r = await api('/payments', {student_id: x.id, amount: v});
          toast(x.name + ' ' + won(v) + ' 수납 완료 · 남은 미납 ' + won(r.unpaid_left));
          go();
        } catch (err) { toast(err.message, true); }
      }}, '수납');
      return h('tr', {}, h('td', {}, avatar(x.name), x.name), h('td', {}, x.class), h('td', {class: 'r strong'}, won(x.unpaid)), h('td', {class: 'r'}, amt, btn));
    });
    const hist = p.items.length ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, '일시'), h('th', {}, '원생'), h('th', {class: 'r'}, '금액'))),
      h('tbody', {}, p.items.map(x => h('tr', {}, h('td', {class: 'muted'}, fmtTime(x.at)), h('td', {}, names[x.student_id] || x.student_id), h('td', {class: 'r'}, won(x.amount))))))
      : empty('수납 기록이 없습니다');
    return h('div', {class: 'grid'},
      card('미납 원생', due.length + '명 · ' + won(due.reduce((t, x) => t + x.unpaid, 0)),
        due.length ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, '이름'), h('th', {}, '반'), h('th', {class: 'r'}, '미납액'), h('th', {class: 'r'}, '수납 처리'))), h('tbody', {}, rows))
          : empty('미납 원생이 없습니다')),
      card('최근 수납', '최근 20건', hist));
  },

  async my() {
    const d = await api('/my');
    const month = new Date().getMonth();
    const days = new Set(d.attendance.filter(x => x.kind === 'in' && new Date(x.at).getMonth() === month).map(x => new Date(x.at).toDateString())).size;
    const last = d.attendance[0];
    return h('div', {},
      h('section', {class: 'welcome'},
        h('div', {}, h('small', {}, d.tenant + ' · ' + d.class), h('h2', {}, d.name + ' 학생, 안녕하세요'),
          h('p', {}, last ? '마지막 기록: ' + fmtTime(last.at) + ' ' + (last.kind === 'in' ? '등원' : '하원') : '아직 출결 기록이 없습니다')),
        avatar(d.name)),
      h('div', {class: 'kpis three'},
        kpi('이번 달 출석', days, '일', 'ok'),
        kpi('납부할 금액', d.unpaid.toLocaleString('ko-KR'), '원', d.unpaid > 0 ? 'alert' : 'ok'),
        kpi('오늘', last && isToday(last.at) ? (last.kind === 'in' ? '등원' : '하원') : '미등원', '', '')),
      d.unpaid > 0 ? h('div', {class: 'notice'}, '미납 수강료 ' + won(d.unpaid) + '이 있습니다. 학원 데스크에서 납부해 주세요.') : null,
      h('div', {class: 'grid'},
        card('내 출결 기록', '최근 30건', feed(d.attendance)),
        card('납부 내역', '최근 10건', d.payments.length ? h('ul', {class: 'feed'}, d.payments.map(x => h('li', {},
          h('span', {class: 'dot in'}), h('b', {}, won(x.amount)), h('span', {class: 'tag in'}, '납부 완료'), h('time', {}, fmtDate(x.at))))) : empty('납부 내역이 없습니다'))));
  },
};

start();
