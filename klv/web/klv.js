/* Общий код виджетов Keller Live Voice. Без внешних зависимостей. */
(function (global) {
  'use strict';

  function qs(name, def) {
    var v = new URLSearchParams(location.search).get(name);
    return v === null ? def : v;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtTime(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    var p = function (n) { return n < 10 ? '0' + n : '' + n; };
    return (h > 0 ? p(h) + ':' : '') + p(m) + ':' + p(s);
  }

  function num(n) {
    return (n || 0).toLocaleString('ru-RU');
  }

  /* Подписка на поток событий. Переподключается сама. */
  function connect(handlers) {
    var source = null;
    function open() {
      source = new EventSource('/events');
      source.onmessage = function (e) {
        var msg;
        try { msg = JSON.parse(e.data); } catch (err) { return; }
        if (msg.type === 'event' && handlers.onEvent) handlers.onEvent(msg.event, msg.speech, msg.stats);
        if (msg.type === 'state' && handlers.onState) handlers.onState(msg);
        if (msg.type === 'status' && handlers.onStatus) handlers.onStatus(msg.state, msg.text, msg.stats);
      };
      source.onerror = function () {
        try { source.close(); } catch (err) {}
        setTimeout(open, 2000);
      };
    }
    open();
  }

  /* Короткий сигнал через Web Audio — свои файлы не нужны. */
  function beep(kind) {
    try {
      var Ctx = global.AudioContext || global.webkitAudioContext;
      if (!Ctx) return;
      var ctx = new Ctx();
      var notes = kind === 'gift' ? [660, 880, 1180] : kind === 'follow' ? [520, 780] : [440];
      notes.forEach(function (f, i) {
        var o = ctx.createOscillator(), g = ctx.createGain();
        o.type = 'sine'; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.12);
        g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + i * 0.12 + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.12 + 0.22);
        o.connect(g); g.connect(ctx.destination);
        o.start(ctx.currentTime + i * 0.12); o.stop(ctx.currentTime + i * 0.12 + 0.25);
      });
      setTimeout(function () { ctx.close(); }, 1200);
    } catch (err) {}
  }

  function applyTheme() {
    var theme = qs('theme', 'dark');
    var font = parseInt(qs('font', '20'), 10);
    document.documentElement.style.setProperty('--font', font + 'px');
    document.body.classList.add('theme-' + theme);
    if (qs('bg', 'transparent') === 'solid') document.body.classList.add('solid');
  }

  global.KLV = { qs: qs, esc: esc, fmtTime: fmtTime, num: num, connect: connect, beep: beep, applyTheme: applyTheme };
})(window);