/* 霜岸电桩 · 园区充电设施服务商官网 —— 页面脚本
   零构建、零外链。数据来自 assets/cases.js（与 02-inputs/cases.csv 由 tools/gen_data.py 同时写出），
   页面上每个读数都由本文件从数据算出来，不写死数字。 */
(function () {
  'use strict';

  var CASES = Array.isArray(window.SA_CASES) ? window.SA_CASES : [];
  var BY_ID = {};
  CASES.forEach(function (c) {
    BY_ID[c.case_id] = c;
  });

  var KEY_LIST = 'sa_inquiry_v1'; // 咨询单（localStorage）
  var KEY_STATE = 'sa_cases_state_v1'; // 案例库筛选状态（sessionStorage，URL 查询串不可用时的后备）

  var TOL_NUM = 1; // 区间匹配容差 = TOL_NUM / TOL_DEN
  var TOL_DEN = 5; // 1/5 = 20%
  var SPACES_MIN = 1;
  var SPACES_MAX = 2000;
  var HOURS_MIN = 5; // 日均时长下限（十分位，0.5 小时）
  var HOURS_MAX = 240; // 日均时长上限（十分位，24.0 小时）
  var DEFAULT_SPACES = 80;
  var DEFAULT_HOURS10 = 60;

  var SORT_OPTIONS = [
    ['id', '默认排序'],
    ['payback', '回收期最短'],
    ['perpile', '单桩投资最低'],
    ['piles', '充电桩最多']
  ];

  function $(id) {
    return document.getElementById(id);
  }

  function esc(value) {
    return String(value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  /* ---------- 派生指标：全部用整数运算，四舍五入到显示位数 ---------- */

  function hours10(c) {
    return Math.round(c.daily_hours * 10);
  }

  // 回收期（月）= invest_cents / monthly_saving_cents，四舍五入到 1 位小数，返回十分位整数
  function payback10(c) {
    return Math.floor((2 * c.invest_cents * 10 + c.monthly_saving_cents) / (2 * c.monthly_saving_cents));
  }

  // 单桩投资（万元）= invest_cents / pile_count / 1e6，四舍五入到 2 位小数，返回百分位整数
  function perPile100(c) {
    var d = c.pile_count * 10000;
    return Math.floor((2 * c.invest_cents + d) / (2 * d));
  }

  // 金额（分）→ 万元，2 位小数
  function wan100(cents) {
    return fmtWan(Math.floor((2 * cents + 10000) / 20000));
  }

  function fmtMonths(v) {
    return Math.floor(v / 10) + '.' + (v % 10);
  }

  function fmtWan(v) {
    var s = String(v);
    while (s.length < 3) {
      s = '0' + s;
    }
    return s.slice(0, -2) + '.' + s.slice(-2);
  }

  function fmtHours(v) {
    return Math.floor(v / 10) + '.' + (v % 10);
  }

  function caseName(c) {
    return c.industry + ' ' + c.case_id.slice(3) + ' 站';
  }

  function byId(a, b) {
    return a.case_id < b.case_id ? -1 : a.case_id > b.case_id ? 1 : 0;
  }

  var SORTS = {
    id: byId,
    payback: function (a, b) {
      return payback10(a) - payback10(b) || byId(a, b);
    },
    perpile: function (a, b) {
      return perPile100(a) - perPile100(b) || byId(a, b);
    },
    piles: function (a, b) {
      return b.pile_count - a.pile_count || byId(a, b);
    }
  };

  function matchCase(c, st) {
    if (st.industry !== 'ALL' && c.industry !== st.industry) {
      return false;
    }
    if (st.power !== 'ALL' && c.power_kw !== st.power) {
      return false;
    }
    if (Math.abs(c.parking_spaces - st.spaces) * TOL_DEN > st.spaces * TOL_NUM) {
      return false;
    }
    if (Math.abs(hours10(c) - st.hours10) * TOL_DEN > st.hours10 * TOL_NUM) {
      return false;
    }
    return true;
  }

  function readouts(list) {
    if (!list.length) {
      return { count: 0, payback: null, perpile: null };
    }
    var minPayback = Infinity;
    var sumInvest = 0;
    var sumPiles = 0;
    list.forEach(function (c) {
      var p = payback10(c);
      if (p < minPayback) {
        minPayback = p;
      }
      sumInvest += c.invest_cents;
      sumPiles += c.pile_count;
    });
    var d = sumPiles * 10000;
    return {
      count: list.length,
      payback: minPayback,
      perpile: Math.floor((2 * sumInvest + d) / (2 * d))
    };
  }

  /* ---------- 咨询单 ---------- */

  function readList() {
    try {
      var arr = JSON.parse(localStorage.getItem(KEY_LIST) || '[]');
      if (!Array.isArray(arr)) {
        return [];
      }
      return arr.filter(function (id) {
        return !!BY_ID[id];
      });
    } catch (err) {
      return [];
    }
  }

  function writeList(ids) {
    try {
      localStorage.setItem(KEY_LIST, JSON.stringify(ids));
    } catch (err) {
      /* 存储不可用时只在当前页生效 */
    }
  }

  function toggleList(id) {
    var ids = readList();
    var i = ids.indexOf(id);
    if (i >= 0) {
      ids.splice(i, 1);
    } else {
      ids.push(id);
    }
    writeList(ids);
    return ids;
  }

  function updateBadge() {
    var el = $('nav-count');
    if (el) {
      el.textContent = String(readList().length);
    }
  }

  /* ---------- 案例库 ---------- */

  function industries() {
    var out = [];
    CASES.forEach(function (c) {
      if (out.indexOf(c.industry) < 0) {
        out.push(c.industry);
      }
    });
    return out;
  }

  function powers() {
    var out = [];
    CASES.forEach(function (c) {
      if (out.indexOf(c.power_kw) < 0) {
        out.push(c.power_kw);
      }
    });
    return out.sort(function (a, b) {
      return a - b;
    });
  }

  function clampInt(v, lo, hi) {
    return Math.min(hi, Math.max(lo, v));
  }

  function defaultState() {
    return { industry: 'ALL', power: 'ALL', sort: 'id', spaces: DEFAULT_SPACES, hours10: DEFAULT_HOURS10, hint: '' };
  }

  function stateQuery(st) {
    return (
      'industry=' + encodeURIComponent(st.industry) +
      '&power=' + encodeURIComponent(st.power) +
      '&sort=' + encodeURIComponent(st.sort) +
      '&spaces=' + st.spaces +
      '&hours=' + fmtHours(st.hours10)
    );
  }

  function parseState(query) {
    var st = defaultState();
    var q = new URLSearchParams(query || '');
    var ind = q.get('industry');
    if (ind === 'ALL' || industries().indexOf(ind) >= 0) {
      st.industry = ind;
    }
    var pw = q.get('power');
    if (pw === 'ALL') {
      st.power = 'ALL';
    } else if (pw !== null && powers().indexOf(parseInt(pw, 10)) >= 0) {
      st.power = parseInt(pw, 10);
    }
    var so = q.get('sort');
    if (SORT_OPTIONS.some(function (o) { return o[0] === so; })) {
      st.sort = so;
    }
    var sp = parseInt(q.get('spaces'), 10);
    if (q.get('spaces') !== null && isFinite(sp)) {
      st.spaces = clampInt(sp, SPACES_MIN, SPACES_MAX);
    }
    var ho = parseFloat(q.get('hours'));
    if (q.get('hours') !== null && isFinite(ho)) {
      st.hours10 = clampInt(Math.round(ho * 10), HOURS_MIN, HOURS_MAX);
    }
    return st;
  }

  function loadState() {
    var query = location.search.replace(/^\?/, '');
    if (!/(^|&)(industry|power|sort|spaces|hours)=/.test(query)) {
      try {
        query = sessionStorage.getItem(KEY_STATE) || '';
      } catch (err) {
        query = '';
      }
    }
    return parseState(query);
  }

  function saveState(st) {
    var query = stateQuery(st);
    try {
      history.replaceState(null, '', '?' + query);
    } catch (err) {
      /* file:// 下个别浏览器不允许改写地址，忽略 */
    }
    try {
      sessionStorage.setItem(KEY_STATE, query);
    } catch (err) {
      /* 同上 */
    }
  }

  function metricHTML(k, v) {
    return '<div class="metric"><dt class="metric__k">' + k + '</dt><dd class="metric__v">' + v + '</dd></div>';
  }

  function cardHTML(c) {
    return (
      '<article class="card" data-case-id="' + esc(c.case_id) + '">' +
      '<p class="card__meta">' + esc(c.industry) + ' · ' + c.power_kw + ' kW · ' + c.pile_count + ' 根桩</p>' +
      '<h3 class="card__title"><a href="case.html?id=' + encodeURIComponent(c.case_id) + '">' + esc(caseName(c)) + '</a></h3>' +
      '<dl class="card__metrics">' +
      metricHTML('车位', c.parking_spaces + ' 个') +
      metricHTML('日均时长', fmtHours(hours10(c)) + ' 小时') +
      metricHTML('回收期', fmtMonths(payback10(c)) + ' 个月') +
      metricHTML('单桩投资', fmtWan(perPile100(c)) + ' 万元') +
      '</dl></article>'
    );
  }

  function emptyHTML() {
    return (
      '<div class="empty" id="empty-state">' +
      '<p class="empty__title">没有匹配的案例</p>' +
      '<p class="empty__text">这个组合下没有落在车位与日均时长区间内的站点，可以放宽行业、功率档，或调整车位与时长。</p>' +
      '<button class="btn btn--ghost empty__btn" type="button" id="empty-reset">清空筛选</button>' +
      '</div>'
    );
  }

  function initCases() {
    var el = {
      industry: $('f-industry'),
      power: $('f-power'),
      sort: $('f-sort'),
      spaces: $('f-spaces'),
      hours: $('f-hours'),
      reset: $('f-reset'),
      hint: $('f-hint'),
      grid: $('grid')
    };
    var st = loadState();
    var hintDefault =
      '车位或日均时长与案例相差超过 ' + (TOL_NUM / TOL_DEN) * 100 + '% 的不计入；回收期 = 总投资 ÷ 月均节省。';

    el.industry.innerHTML =
      '<option value="ALL">全部行业</option>' +
      industries().map(function (v) {
        return '<option value="' + esc(v) + '">' + esc(v) + '</option>';
      }).join('');
    el.power.innerHTML =
      '<option value="ALL">全部功率档</option>' +
      powers().map(function (v) {
        return '<option value="' + v + '">' + v + ' kW</option>';
      }).join('');
    el.sort.innerHTML = SORT_OPTIONS.map(function (o) {
      return '<option value="' + o[0] + '">' + o[1] + '</option>';
    }).join('');

    function syncControls() {
      el.industry.value = st.industry;
      el.power.value = String(st.power);
      el.sort.value = st.sort;
      el.spaces.value = String(st.spaces);
      el.hours.value = fmtHours(st.hours10);
    }

    function renderHint() {
      if (st.hint) {
        el.hint.textContent = st.hint;
        el.hint.className = 'filters__hint is-warn';
        el.hint.setAttribute('data-accent', 'state');
      } else {
        el.hint.textContent = hintDefault;
        el.hint.className = 'filters__hint';
        el.hint.removeAttribute('data-accent');
      }
    }

    function setReadout(id, label, num, unit) {
      $(id).innerHTML =
        '<p class="readout__label">' + label + '</p>' +
        '<p class="readout__value"><span class="readout__num">' + num + '</span>' +
        (unit ? '<span class="readout__unit">' + unit + '</span>' : '') +
        '</p>';
    }

    function renderReadouts(list) {
      var r = readouts(list);
      setReadout('readout-count', '匹配案例数', String(r.count), '个');
      setReadout('readout-payback', '最短回收期', r.payback === null ? '—' : fmtMonths(r.payback), r.payback === null ? '' : '个月');
      setReadout('readout-perpile', '平均单桩投资', r.perpile === null ? '—' : fmtWan(r.perpile), r.perpile === null ? '' : '万元');
    }

    function render() {
      var list = CASES.filter(function (c) {
        return matchCase(c, st);
      });
      list.sort(SORTS[st.sort]);
      el.grid.innerHTML = list.length ? list.map(cardHTML).join('') : emptyHTML();
      renderReadouts(list);
      renderHint();
      saveState(st);
    }

    function onSpaces(commit) {
      var raw = el.spaces.value.trim();
      var n = raw === '' ? NaN : Number(raw);
      if (!isFinite(n)) {
        st.hint = '请输入车位数量，暂按 ' + st.spaces + ' 计算。';
        if (commit) {
          el.spaces.value = String(st.spaces);
          st.hint = '';
        }
      } else if (Number.isInteger(n) && n < SPACES_MIN) {
        // 0 或负数不可能是合法值的前缀：立即钳制并改写输入框
        st.spaces = SPACES_MIN;
        el.spaces.value = String(SPACES_MIN);
        st.hint = '车位不能小于 ' + SPACES_MIN + '，已按 ' + SPACES_MIN + ' 计算。';
      } else {
        var v = clampInt(Math.round(n), SPACES_MIN, SPACES_MAX);
        st.spaces = v;
        if (v !== n) {
          st.hint = '车位需为 ' + SPACES_MIN + '–' + SPACES_MAX + ' 的整数，已按 ' + v + ' 计算。';
          if (commit) {
            el.spaces.value = String(v);
          }
        } else {
          st.hint = '';
        }
      }
      render();
    }

    function onHours(commit) {
      var raw = el.hours.value.trim();
      var n = raw === '' ? NaN : Number(raw);
      if (!isFinite(n)) {
        st.hint = '请输入日均时长，暂按 ' + fmtHours(st.hours10) + ' 小时计算。';
        if (commit) {
          el.hours.value = fmtHours(st.hours10);
          st.hint = '';
        }
      } else {
        var v = clampInt(Math.round(n * 10), HOURS_MIN, HOURS_MAX);
        st.hours10 = v;
        if (v !== Math.round(n * 10)) {
          st.hint =
            '日均时长需在 ' + fmtHours(HOURS_MIN) + '–' + fmtHours(HOURS_MAX) + ' 小时之间，已按 ' + fmtHours(v) + ' 小时计算。';
        } else {
          st.hint = '';
        }
        if (commit) {
          el.hours.value = fmtHours(v);
        }
      }
      render();
    }

    function resetAll() {
      st = defaultState();
      syncControls();
      render();
    }

    el.industry.addEventListener('change', function () {
      st.industry = el.industry.value;
      st.hint = '';
      render();
    });
    el.power.addEventListener('change', function () {
      st.power = el.power.value === 'ALL' ? 'ALL' : parseInt(el.power.value, 10);
      st.hint = '';
      render();
    });
    el.sort.addEventListener('change', function () {
      st.sort = el.sort.value;
      st.hint = '';
      render();
    });
    el.spaces.addEventListener('input', function () {
      onSpaces(false);
    });
    el.spaces.addEventListener('change', function () {
      onSpaces(true);
    });
    el.hours.addEventListener('input', function () {
      onHours(false);
    });
    el.hours.addEventListener('change', function () {
      onHours(true);
    });
    [el.spaces, el.hours].forEach(function (input) {
      input.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          input.blur();
        }
      });
    });
    el.reset.addEventListener('click', resetAll);
    el.grid.addEventListener('click', function (e) {
      if (e.target && e.target.id === 'empty-reset') {
        resetAll();
      }
    });

    syncControls();
    render();
  }

  /* ---------- 案例页 ---------- */

  function specHTML(k, v) {
    return '<div class="spec"><dt class="spec__k">' + k + '</dt><dd class="spec__v">' + v + '</dd></div>';
  }

  function backHref() {
    var query = '';
    try {
      query = sessionStorage.getItem(KEY_STATE) || '';
    } catch (err) {
      query = '';
    }
    return query ? 'cases.html?' + query : 'cases.html';
  }

  function initCase() {
    var root = $('case-root');
    var id = new URLSearchParams(location.search).get('id');
    var c = id ? BY_ID[id] : null;
    if (!c) {
      root.innerHTML =
        '<div class="notfound" id="case-notfound">' +
        '<p class="empty__title">没有找到这个案例</p>' +
        '<p class="empty__text">案例编号不存在或已变更，请回到案例库重新选择。</p>' +
        '<a class="btn btn--ghost empty__btn" href="cases.html">返回案例库</a>' +
        '</div>';
      return;
    }
    var related = CASES.filter(function (o) {
      return o.industry === c.industry && o.case_id !== c.case_id;
    }).sort(byId).slice(0, 3);
    var back = backHref();
    root.innerHTML =
      '<a class="back" href="' + esc(back) + '">← 返回案例库</a>' +
      '<div class="case-head">' +
      '<div>' +
      '<h1 class="page-title">' + esc(caseName(c)) + '</h1>' +
      '<p class="case-meta">' + esc(c.industry) + ' · ' + c.power_kw + ' kW · 案例编号 ' + esc(c.case_id) + '</p>' +
      '</div>' +
      '<div class="case-actions">' +
      '<button class="btn btn--primary" type="button" id="case-toggle">加入咨询单</button>' +
      '<a class="btn btn--ghost" href="' + esc(back) + '">返回案例库</a>' +
      '</div></div>' +
      '<dl class="specs" id="case-specs">' +
      specHTML('总投资', wan100(c.invest_cents) + ' 万元') +
      specHTML('月均节省', wan100(c.monthly_saving_cents) + ' 万元') +
      specHTML('回收期', fmtMonths(payback10(c)) + ' 个月') +
      specHTML('单桩投资', fmtWan(perPile100(c)) + ' 万元') +
      specHTML('充电桩', c.pile_count + ' 根') +
      specHTML('功率', c.power_kw + ' kW') +
      specHTML('车位', c.parking_spaces + ' 个') +
      specHTML('日均时长', fmtHours(hours10(c)) + ' 小时') +
      '</dl>' +
      '<p class="case-note">充电桩按园区用电负荷分期投放，夜间谷电时段集中补能；本页的回收期与单桩投资由案例数据直接推导。</p>' +
      '<section class="section related" aria-labelledby="related-title">' +
      '<h2 class="section__title" id="related-title">同行业其他案例</h2>' +
      '<div class="related__list" id="related-list">' +
      related.map(function (o) {
        return (
          '<a class="related__item" href="case.html?id=' + encodeURIComponent(o.case_id) + '">' +
          '<span class="entry__name">' + esc(caseName(o)) + '</span>' +
          '<span class="entry__meta">' + o.power_kw + ' kW · 回收期 ' + fmtMonths(payback10(o)) + ' 个月</span></a>'
        );
      }).join('') +
      '</div></section>';

    var button = $('case-toggle');
    function syncButton() {
      var inList = readList().indexOf(c.case_id) >= 0;
      button.textContent = inList ? '移出咨询单' : '加入咨询单';
      button.className = inList ? 'btn btn--ghost' : 'btn btn--primary';
      button.setAttribute('data-in-list', inList ? 'true' : 'false');
    }
    button.addEventListener('click', function () {
      toggleList(c.case_id);
      syncButton();
      updateBadge();
    });
    syncButton();
  }

  /* ---------- 合作咨询 ---------- */

  function validate(v) {
    var errors = {};
    if (v.name.length < 2 || v.name.length > 20) {
      errors.name = '请填写姓名（2–20 个字）。';
    }
    if (!/^1[3-9]\d{9}$/.test(v.phone)) {
      errors.phone = '请填写 11 位手机号。';
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.email)) {
      errors.email = '请填写有效的邮箱地址。';
    }
    if (v.message.length < 10 || v.message.length > 500) {
      errors.message = '留言请写 10–500 个字。';
    }
    return errors;
  }

  function initContact() {
    var form = $('contact-form');
    var submit = $('contact-submit');
    var listBox = $('inquiry-list');
    var success = $('contact-success');
    var fields = ['name', 'phone', 'email', 'message'];

    function renderList() {
      var ids = readList();
      if (!ids.length) {
        listBox.innerHTML = '<p class="inquiry__empty" id="inquiry-empty">咨询单是空的。先到案例页把想了解的站点加入咨询单，再回来留言。</p>';
      } else {
        listBox.innerHTML = ids.map(function (id) {
          var c = BY_ID[id];
          return (
            '<div class="inquiry__item" data-case-id="' + esc(id) + '">' +
            '<div><span class="inquiry__name">' + esc(caseName(c)) + '</span>' +
            '<span class="inquiry__meta">' + c.power_kw + ' kW · ' + c.pile_count + ' 根桩 · 回收期 ' + fmtMonths(payback10(c)) + ' 个月</span></div>' +
            '<button class="inquiry__remove" type="button" data-remove="' + esc(id) + '">移除</button>' +
            '</div>'
          );
        }).join('');
      }
      submit.disabled = ids.length === 0;
      $('success-count').textContent = String(ids.length);
      updateBadge();
    }

    function showErrors(errors) {
      fields.forEach(function (k) {
        var input = $('c-' + k);
        var box = $('c-' + k + '-error');
        var msg = errors[k] || '';
        box.textContent = msg;
        if (msg) {
          input.setAttribute('aria-invalid', 'true');
          input.setAttribute('data-accent', 'state');
          box.setAttribute('data-accent', 'state');
        } else {
          input.removeAttribute('aria-invalid');
          input.removeAttribute('data-accent');
          box.removeAttribute('data-accent');
        }
      });
    }

    function values() {
      return {
        name: $('c-name').value.trim(),
        phone: $('c-phone').value.trim(),
        email: $('c-email').value.trim(),
        message: $('c-message').value.trim()
      };
    }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (submit.disabled) {
        return;
      }
      var errors = validate(values());
      showErrors(errors);
      var first = fields.filter(function (k) {
        return errors[k];
      })[0];
      if (first) {
        $('c-' + first).focus();
        return;
      }
      form.hidden = true;
      success.hidden = false;
    });

    $('contact-again').addEventListener('click', function () {
      form.reset();
      showErrors({});
      success.hidden = true;
      form.hidden = false;
    });

    listBox.addEventListener('click', function (e) {
      var id = e.target && e.target.getAttribute ? e.target.getAttribute('data-remove') : null;
      if (id) {
        toggleList(id);
        renderList();
      }
    });

    renderList();
  }

  /* ---------- 首页 ---------- */

  function initIndex() {
    var featured = CASES.slice().sort(SORTS.payback).slice(0, 3);
    var best = readouts(CASES);
    $('entry-sub').textContent =
      '共 ' + CASES.length + ' 个案例，覆盖 ' + industries().length + ' 个行业；全库最短回收期 ' +
      (best.payback === null ? '—' : fmtMonths(best.payback)) + ' 个月。';
    $('entry-all').textContent = '查看全部 ' + CASES.length + ' 个案例';
    $('entry-list').innerHTML = featured.map(function (c) {
      return (
        '<a class="entry__item" href="case.html?id=' + encodeURIComponent(c.case_id) + '">' +
        '<span class="entry__name">' + esc(caseName(c)) + '</span>' +
        '<span class="entry__meta">' + esc(c.industry) + ' · ' + c.power_kw + ' kW · 回收期 ' + fmtMonths(payback10(c)) + ' 个月</span></a>'
      );
    }).join('');
  }

  /* ---------- 启动 ---------- */

  updateBadge();
  var page = document.body.getAttribute('data-page');
  if (page === 'index') {
    initIndex();
  } else if (page === 'cases') {
    initCases();
  } else if (page === 'case') {
    initCase();
  } else if (page === 'contact') {
    initContact();
  }
})();
