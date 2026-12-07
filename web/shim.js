// Minimal stand-in for the Claude dashboard runtime, so the page runs as a plain HTML file.
// It serves the data embedded by update.py and redraws on resize and tab changes.
window.dash = (function () {
  var RAW = JSON.parse(document.getElementById('dash-data').textContent);
  var calcs = {}, cache = {}, draws = [], hooks = [];
  var dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  var colors = dark
    ? ['#5b9bd5', '#e06c5a', '#5fb37c', '#e0b04a', '#a58bd6', '#4fb3b3']
    : ['#1f5fa8', '#c2402e', '#2e7d4f', '#c58a00', '#6a4fa3', '#2b8a8a'];
  function data(id) {
    if (Object.prototype.hasOwnProperty.call(RAW, id)) {
      var v = RAW[id];
      return { status: v === null ? 'error' : 'ok', data: v === null ? [] : v };
    }
    var c = calcs[id];
    if (c) {
      if (!(id in cache)) {
        try {
          var ins = c.inputs.map(function (i) { return data(i); });
          cache[id] = ins.every(function (d) { return d.status === 'ok'; }) ? c.fn.apply(null, ins.map(function (d) { return d.data; })) : null;
        } catch (e) { console.error('calc ' + id, e); cache[id] = null; }
      }
      return cache[id] === null ? { status: 'error', data: [] } : { status: 'ok', data: cache[id] };
    }
    return { status: 'missing', data: [] };
  }
  function runDraws() {
    hooks.forEach(function (h) { try { h(); } catch (e) { console.error(e); } });
    draws.forEach(function (d) {
      var name = d[0], fn = d[1];
      document.querySelectorAll('[data-draw="' + name + '"]').forEach(function (el) {
        if (el.closest('[hidden]')) return;
        try { (typeof fn === 'function' ? fn : fn.update)(el); } catch (e) { console.error('draw ' + name, e); }
      });
    });
  }
  var timer = null;
  function later() { clearTimeout(timer); timer = setTimeout(runDraws, 100); }
  return {
    colors: colors,
    data: data,
    calc: function (id, c) { calcs[id] = c; },
    loader: function () {},
    draw: function (name, fn) { draws.push([name, fn]); },
    onData: function (fn) { hooks.push(fn); },
    setLink: function (id) { try { history.replaceState(null, '', '#' + id); } catch (e) { /* file pages may refuse */ } },
    params: function () { return {}; }, setParams: function () {}, resetParams: function () {}, refresh: function () {},
    _start: function () {
      runDraws();
      window.addEventListener('resize', later);
      var mo = new MutationObserver(later);
      document.querySelectorAll('section[data-section]').forEach(function (s) { mo.observe(s, { attributes: true, attributeFilter: ['hidden'] }); });
      window.addEventListener('beforeprint', runDraws);
    },
  };
})();
