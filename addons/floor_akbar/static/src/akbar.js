/** @odoo-module ignore **/
/* Osprey, the OrderShed assistant. One file for every place it appears:
     - ordershed.com:  <script src="/akbar.js" data-endpoint="/api/floor/akbar/" defer></script>
     - Floor (portal and back office): loaded by the add-on floor_akbar, endpoint /akbar/v1
   This file lives in ordershed-floor/addons/floor_akbar/static/src/akbar.js. The website keeps an exact copy.
   Everything shown comes from the server as data and is written as text, never as HTML. */
(function () {
  "use strict";
  if (window.top !== window.self || document.getElementById("osprey-chat")) return;
  var tag = document.currentScript, set = (tag && tag.dataset) || {};
  var URL_ = set.endpoint || "/akbar/v1";
  var inFloor = !set.endpoint && /^\/(odoo|web)(\/|$|\?)/.test(location.pathname) && !/^\/web\/(login|signup|reset)/.test(location.pathname);
  var MAX = 3 * 1024 * 1024, KEY = "akbar.chat", ON = "akbar.on", SEEN = "akbar.hello";
  var ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,.step,.stp,.iges,.igs,.dxf,.dwg,.stl,.xlsx,.xls,.csv,.zip";
  var calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  function keep(k, v) { try { if (v === undefined) return sessionStorage.getItem(k); if (v === null) sessionStorage.removeItem(k); else sessionStorage.setItem(k, v); } catch (e) {} return null; }
  function el(name, cls, text) { var n = document.createElement(name); if (cls) n.className = cls; if (text !== undefined && text !== null) n.textContent = text; return n; }
  function track(name, data) { if (window.osTrack) window.osTrack("akbar_" + name, data || {}); }

  function call(data) {
    data.token = keep(KEY) || undefined;
    if (inFloor) data.page = location.pathname;
    return fetch(URL_, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) })
      .then(function (r) { return r.json().catch(function () { return { ok: false, off: r.status === 404 }; }); });
  }

  // ---- the mascot: an osprey in a safety helmet, with a hex nut on its chest ---------------
  // White edges keep it clear on the dark website, on white Floor pages and in the chat header.
  var BIRD = '<svg class="bird" viewBox="0 0 120 120" aria-hidden="true"><g class="bob"><path d="M17 118C15 91 31 77 60 77s45 14 43 41z" fill="#2F6BAD" stroke="#fff" stroke-width="2.5"/><path d="M41 118c-3-20 4-34 19-34s22 14 19 34z" fill="#fff"/><path d="M27 118c-1-10 1-18 6-25M93 118c1-10-1-18-6-25" fill="none" stroke="#0B2A5B" stroke-width="3" stroke-linecap="round"/>' +
    '<g class="nut"><path d="M60 95l9.5 5.5v11L60 117l-9.5-5.5v-11z" fill="#F2B233" stroke="#0B2A5B" stroke-width="2.4" stroke-linejoin="round"/><circle cx="60" cy="106" r="4" fill="#fff" stroke="#0B2A5B" stroke-width="2.4"/></g>' +
    '<g class="head"><path d="M27 50c0-22 13-34 33-34s33 12 33 34c0 21-14 33-33 33S27 71 27 50z" fill="#fff" stroke="#8FB2E3" stroke-width="2.2"/><path d="M31 48c8-5 18-4 22 4 2 8-4 15-12 15-3 1-5 3-6 6-4-6-6-16-4-25zM89 48c-8-5-18-4-22 4-2 8 4 15 12 15 3 1 5 3 6 6 4-6 6-16 4-25z" fill="#0B2A5B"/>' +
    '<g class="eyes"><circle cx="43" cy="56" r="8" fill="#F2B233"/><circle cx="77" cy="56" r="8" fill="#F2B233"/><g class="look"><circle cx="44" cy="56" r="4.8" fill="#0B2A5B"/><circle cx="76" cy="56" r="4.8" fill="#0B2A5B"/><circle cx="45.6" cy="54.4" r="1.8" fill="#fff"/><circle cx="77.6" cy="54.4" r="1.8" fill="#fff"/></g></g>' +
    '<path d="M52 60c4-4 12-4 16 0 1 8-3 14-8 19-5-5-9-11-8-19z" fill="#33445E"/><path d="M52.4 62c4-3 11-3 15.2 0" fill="none" stroke="#F2B233" stroke-width="3" stroke-linecap="round"/><path d="M29 38C29 17 42 6 60 6s31 11 31 32z" fill="#2F6BAD" stroke="#fff" stroke-width="2.4"/><path d="M53 7c0-3 14-3 14 0v24H53z" fill="#BFD3F2"/><path d="M22 40c0-4 3-6 7-6h62c4 0 7 2 7 6s-3 5-7 5C80 41 40 41 29 45c-4 0-7-1-7-5z" fill="#0B2A5B" stroke="#fff" stroke-width="2.2"/></g></g></svg>';

  var CSS = ":host{all:initial}*{box-sizing:border-box}" +
    ".root{--navy:#0B2A5B;--blue:#2F6BAD;--mid:#5B8BD0;--sky:#BFD3F2;--pale:#EEF3FA;--line:#DCE6F5;--soft:#4A5A70;position:fixed;bottom:20px;z-index:1040;font:500 15px/1.45 Figtree,'Segoe UI',system-ui,sans-serif;color:var(--navy);-webkit-font-smoothing:antialiased}" +
    ".root.right{right:20px}.root.left{left:16px;bottom:14px}button,input,textarea,select{font:inherit;color:inherit}button{cursor:pointer}" +
    ":focus-visible{outline:3px solid var(--mid);outline-offset:2px}" +
    ".launch{display:block;border:0;background:none;padding:0;text-align:center;position:relative}" +
    ".launch .bird{width:92px;height:auto;display:block;margin:0 auto -9px;filter:drop-shadow(0 8px 8px rgba(11,42,91,.28))}" +
    ".launch .pad{display:inline-block;background:var(--navy);color:#fff;border:2px solid #fff;border-radius:999px;padding:6px 16px;font-weight:700;font-size:14px;box-shadow:0 8px 20px -8px rgba(11,42,91,.6)}" +
    ".left .launch .bird{width:62px;margin-bottom:0}.left .launch .pad{display:none}" +
    ".open .launch,.open .hint{display:none}" +
    ".hint{position:absolute;bottom:calc(100% + 6px);width:236px;background:#fff;border-radius:16px;padding:12px 34px 12px 14px;box-shadow:0 16px 40px -12px rgba(11,42,91,.45);font-size:14.5px;text-align:left}" +
    ".right .hint{right:0}.left .hint{left:0}.hint button{border:0;background:none;padding:0;text-align:left;font-weight:600}.hint .x{position:absolute;top:4px;right:4px;width:28px;height:28px;font-size:18px;line-height:1;text-align:center;color:var(--soft);font-weight:500}" +
    ".panel{display:none;flex-direction:column;width:392px;max-width:calc(100vw - 24px);height:min(660px,calc(100vh - 40px));height:min(660px,calc(100dvh - 40px));background:#fff;border-radius:22px;overflow:hidden;box-shadow:0 30px 80px -20px rgba(11,42,91,.55),0 0 0 1px rgba(11,42,91,.08)}" +
    ".open .panel{display:flex}" +
    ".top{display:flex;align-items:center;gap:10px;background:var(--navy);color:#fff;padding:10px 10px 10px 14px}.top .bird{width:50px;flex:none}.top b{display:block;font-weight:800;font-size:17px;line-height:1.2}.top small{font-size:13px;color:var(--sky)}.top .who{flex:1;min-width:0}" +
    ".top button{border:0;background:rgba(255,255,255,.12);color:#fff;border-radius:10px;height:36px;min-width:36px;padding:0 10px;font-size:13px;font-weight:600}" +
    ".log{flex:1;overflow-y:auto;padding:16px 14px;background:var(--pale);display:flex;flex-direction:column;gap:10px;overscroll-behavior:contain}" +
    ".m{max-width:88%;padding:10px 14px;border-radius:18px;background:#fff;white-space:pre-wrap;overflow-wrap:anywhere;align-self:flex-start;border-bottom-left-radius:6px}.m a{color:var(--blue);font-weight:600}" +
    ".m.me{align-self:flex-end;background:var(--navy);color:#fff;border-radius:18px;border-bottom-right-radius:6px}.m.err{background:#FDECEA;color:#7A1C12}" +
    ".rate{display:flex;gap:4px;margin:-6px 0 0 6px;align-self:flex-start;align-items:center;font-size:12.5px;color:var(--soft);flex-wrap:wrap}.rate button{border:0;background:none;color:var(--soft);padding:4px 7px;border-radius:8px;font-size:12.5px;font-weight:600}.rate button:hover{background:var(--line)}" +
    ".rate input{flex:1;min-width:150px;border:1.5px solid var(--line);border-radius:10px;padding:5px 9px;background:#fff;font-size:13px}" +
    ".btns{display:flex;flex-wrap:wrap;gap:8px}.chip{border:1.5px solid var(--navy);background:#fff;color:var(--navy);border-radius:999px;padding:8px 14px;font-weight:700;font-size:14px;text-decoration:none;text-align:left}.chip:hover{background:var(--navy);color:#fff}.chip:disabled{opacity:.45;pointer-events:none}" +
    ".card{background:#fff;border-radius:18px;padding:14px;display:grid;gap:10px}.card h4{margin:0;font-size:16px;font-weight:800}" +
    ".row{display:grid;gap:1px;padding:8px 0;border-top:1px solid var(--line)}.row:first-of-type{border-top:0;padding-top:0}.row:last-child{padding-bottom:0}.row b{font-weight:700}.row span{color:var(--soft);font-size:14px;overflow-wrap:anywhere;white-space:pre-wrap}" +
    ".card.pairs .row b{font-size:13px;color:var(--soft);font-weight:600}.card.pairs .row span{color:var(--navy);font-size:15px;font-weight:600}" +
    "label{display:grid;gap:4px;font-weight:700;font-size:13.5px}label i{font-style:normal;font-weight:500;color:var(--soft)}" +
    "label input,label select,label textarea,.code input{width:100%;border:2px solid var(--line);border-radius:12px;padding:9px 11px;background:#fff;font-weight:500;font-size:16px}label textarea{min-height:84px;resize:vertical}label :focus,.code input:focus{border-color:var(--navy);outline:0}label .bad{border-color:#C0392B}" +
    ".go{border:0;background:var(--navy);color:#fff;border-radius:999px;padding:12px 18px;font-weight:700}.go:disabled{opacity:.5}.no{border:0;background:var(--line);border-radius:999px;padding:12px 18px;font-weight:700}.two{display:flex;gap:8px}.two .go{flex:1}.say{font-size:13.5px;color:var(--soft);margin:0}.say.bad{color:#A5281B;font-weight:600}" +
    ".path{list-style:none;margin:0;padding:0}.path li{position:relative;padding:0 0 11px 28px;color:var(--soft);display:flex;justify-content:space-between;gap:10px}.path li:last-child{padding-bottom:0}.path li::before{content:'';position:absolute;left:3px;top:4px;width:12px;height:12px;border-radius:50%;border:2px solid var(--sky);background:#fff;z-index:1}.path li::after{content:'';position:absolute;left:10px;top:16px;bottom:-4px;width:2px;background:var(--sky)}.path li:last-child::after{display:none}" +
    ".path .done{color:var(--navy);font-weight:600}.path .done::before{background:var(--navy);border-color:var(--navy)}.path .done::after{background:var(--navy)}.path .now{color:var(--navy);font-weight:800}.path .now::before{border-color:var(--mid);background:var(--mid);box-shadow:0 0 0 4px var(--line)}.path .skipped::before{border-style:dashed}.path time{font-weight:500;font-size:13px;color:var(--soft);white-space:nowrap}" +
    ".wait{align-self:flex-start;display:flex;align-items:center;gap:8px;color:var(--soft);font-size:14px}.wait .bird{width:48px}" +
    ".files{display:flex;flex-wrap:wrap;gap:6px;padding:8px 12px 0;background:#fff}.files span{background:var(--pale);border-radius:10px;padding:4px 4px 4px 10px;font-size:13px;display:flex;align-items:center;gap:2px;max-width:100%}.files button{border:0;background:none;width:26px;height:26px;font-size:16px;line-height:1}" +
    ".bar{display:flex;gap:6px;align-items:flex-end;padding:10px;background:#fff;border-top:1px solid var(--line)}.bar textarea{flex:1;border:2px solid var(--line);border-radius:18px;padding:9px 14px;resize:none;max-height:120px;height:44px;font-size:16px;line-height:1.4;background:#fff}.bar textarea:focus{outline:0;border-color:var(--navy)}" +
    ".ico{border:0;width:44px;height:44px;border-radius:50%;display:grid;place-items:center;flex:none;background:var(--pale)}.ico svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}.ico.send{background:var(--navy);color:#fff}.ico:disabled{opacity:.45}" +
    ".foot{margin:0;padding:0 14px 10px;background:#fff;font-size:12px;color:var(--soft);text-align:center}.foot a{color:inherit}" +
    ".bob{animation:bob 3.6s ease-in-out infinite}.eyes{animation:blink 5.2s linear infinite;transform-box:fill-box;transform-origin:center}.look{animation:look 7s ease-in-out infinite}" +
    ".nut{transform-origin:60px 106px}.busy .nut{animation:turn 1.4s linear infinite}.busy .head{animation:tilt 1.6s ease-in-out infinite;transform-origin:60px 78px}" +
    "@keyframes bob{0%,100%{transform:none}50%{transform:translateY(-2px)}}@keyframes blink{0%,94%,100%{transform:none}97%{transform:scaleY(.08)}}@keyframes look{0%,42%,100%{transform:none}50%,62%{transform:translateX(-2px)}74%,88%{transform:translateX(2px)}}@keyframes turn{to{transform:rotate(360deg)}}@keyframes tilt{0%,100%{transform:rotate(-5deg)}50%{transform:rotate(5deg)}}" +
    "@media (max-width:640px){.root.right{right:10px;bottom:76px}.launch .bird{width:74px}.launch .pad{font-size:13px;padding:5px 12px}.root.open{inset:0;bottom:0;right:0;left:0}.open .panel{width:100%;max-width:none;height:100%;border-radius:0}}" +
    "@media (prefers-reduced-motion:reduce){.bob,.eyes,.look,.nut,.head{animation:none!important}}@media print{.root{display:none}}";

  var host = el("div"); host.id = "osprey-chat";
  var shadow = host.attachShadow({ mode: "open" });
  var style = el("style", null, CSS); shadow.appendChild(style);
  var root = el("div", "root " + (inFloor ? "left" : "right")); shadow.appendChild(root);

  function bird() { var s = el("span"); s.innerHTML = BIRD; return s.firstChild; }
  function icon(d) { var s = el("span"); s.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>'; return s.firstChild; }

  var launch = el("button", "launch"); launch.type = "button"; launch.setAttribute("aria-label", "Ask Osprey, the OrderShed assistant");
  launch.appendChild(bird()); launch.appendChild(el("span", "pad", "Ask Osprey"));
  var panel = el("section", "panel"); panel.setAttribute("role", "dialog"); panel.setAttribute("aria-label", "Osprey assistant");
  var top = el("div", "top"), who = el("div", "who"), again = el("button", null, "New chat"), shut = el("button", null, "Close");
  top.appendChild(bird()); who.appendChild(el("b", null, "Osprey")); who.appendChild(el("small", null, inFloor ? "Your Floor assistant" : "Your order assistant"));
  top.appendChild(who); top.appendChild(again); top.appendChild(shut); again.type = shut.type = "button";
  var log = el("div", "log"); log.setAttribute("role", "log"); log.setAttribute("aria-live", "polite"); log.tabIndex = 0;
  var tray = el("div", "files"); tray.hidden = true;
  var bar = el("form", "bar"), clip = el("button", "ico"), pick = el("input"), box = el("textarea"), send = el("button", "ico send");
  clip.type = "button"; clip.setAttribute("aria-label", "Attach a drawing or list"); clip.appendChild(icon("M20 11.5 12 19.4a5 5 0 0 1-7.1-7.1l8.5-8.4a3.3 3.3 0 0 1 4.7 4.7l-8.4 8.4a1.7 1.7 0 0 1-2.4-2.4l7.6-7.5"));
  pick.type = "file"; pick.multiple = true; pick.accept = ACCEPT; pick.hidden = true;
  box.rows = 1; box.placeholder = "Write to Osprey"; box.setAttribute("aria-label", "Write to Osprey"); box.maxLength = 4000;
  send.type = "submit"; send.setAttribute("aria-label", "Send"); send.appendChild(icon("M5 12h14M13 6l6 6-6 6"));
  [clip, pick, box, send].forEach(function (n) { bar.appendChild(n); });
  var foot = el("p", "foot", inFloor ? "Osprey can be wrong. Check before you act. Chats are saved."
    : "AI can be wrong; our team confirms prices and dates. Chats are saved. ");
  if (!inFloor) { var pv = el("a", null, "Privacy"); pv.href = "https://www.ordershed.com/privacy/"; pv.target = "_blank"; pv.rel = "noopener"; foot.appendChild(pv); }
  [top, log, tray, bar, foot].forEach(function (n) { panel.appendChild(n); });
  root.appendChild(panel); root.appendChild(launch);

  // ---- talking to the server ---------------------------------------------------------------
  var busy = false, files = [], started = false, waitRow = null;

  function setBusy(on, text) {
    busy = on; send.disabled = on; root.classList.toggle("busy", on);
    if (waitRow) { waitRow.remove(); waitRow = null; }
    if (on) { waitRow = el("div", "wait"); waitRow.appendChild(bird()); waitRow.appendChild(el("span", null, text || "Looking it up")); log.appendChild(waitRow); down(); }
  }
  function down() { log.scrollTop = log.scrollHeight; }
  function note(text) { var m = el("div", "m err", text); m.setAttribute("role", "alert"); log.appendChild(m); down(); }

  function ask(data, done, text) {
    if (busy) return Promise.resolve(false);
    setBusy(true, text);
    var last = waitRow.previousSibling;
    return call(data).then(function (res) {
      setBusy(false);
      if (res.ok) {
        (res.messages || []).forEach(show); if (done) done(res);
        // a long answer is read from its first line, not from its end
        var first = last && last.isConnected ? last.nextSibling : null;
        if (first) log.scrollTop += first.getBoundingClientRect().top - log.getBoundingClientRect().top - 12;
        return true;
      }
      if (res.gone) { keep(KEY, null); started = false; log.textContent = ""; note(res.error); start(); return false; }
      note(res.error || "That did not go through. Please try again, or email office@nautomationlabs.com."); return false;
    }).catch(function () { setBusy(false); note("No connection just now. Please try again."); return false; });
  }

  function start() {
    if (started || busy) return; started = true;
    ask({ op: "open", start: true, page: location.pathname }, function (res) { keep(KEY, res.token); }).then(function (ok) { if (!ok) started = false; });
  }

  function open(first) {
    root.classList.add("open"); hideHint(); track("opened", { page: location.pathname });
    start(); if (!first) setTimeout(function () { box.focus(); }, 50);
  }
  function close() { root.classList.remove("open"); launch.focus(); }

  // ---- drawing messages ----------------------------------------------------------------------
  function safe(url) { return /^https?:\/\//i.test(url || "") ? url : null; }
  function words(node, text) {
    text.split(/(https?:\/\/[^\s<>"')]+[^\s<>"').,])/g).forEach(function (part, i) {
      if (i % 2) { var a = el("a", null, part); a.href = part; a.target = "_blank"; a.rel = "noopener"; node.appendChild(a); }
      else node.appendChild(document.createTextNode(part));
    });
  }

  function show(msg) {
    if (msg.text) { var m = el("div", "m" + (msg.from === "person" ? " me" : "")); words(m, msg.text); log.appendChild(m); }
    (msg.cards || []).forEach(function (c) { var n = CARD[c.type] && CARD[c.type](c); if (n) log.appendChild(n); });
    if (msg.from === "akbar" && log.querySelector(".me")) log.appendChild(rate(msg));
    down();
  }

  function rate(msg) {
    var r = el("div", "rate");
    if (msg.rating) { r.textContent = msg.rating === "up" ? "Marked helpful" : "Marked not helpful"; return r; }
    [["up", "Helpful"], ["down", "Not helpful"]].forEach(function (p) {
      var b = el("button", null, p[1]); b.type = "button";
      b.addEventListener("click", function () {
        call({ op: "rate", message: msg.id, rating: p[0] }).catch(function () {}); r.textContent = "Thank you.";
        if (p[0] === "down") {
          var f = el("form"), i = el("input"); f.style.display = "contents"; i.placeholder = "What was wrong?"; i.setAttribute("aria-label", "What was wrong?"); i.maxLength = 500;
          var s = el("button", null, "Send"); f.appendChild(i); f.appendChild(s); r.appendChild(f); i.focus();
          f.addEventListener("submit", function (e) { e.preventDefault(); if (i.value.trim()) call({ op: "rate", message: msg.id, rating: "down", note: i.value }).catch(function () {}); r.textContent = "Thank you. The team will check it."; });
        }
      });
      r.appendChild(b);
    });
    return r;
  }

  function list(c, cls) {
    var n = el("div", "card " + (cls || "")); if (c.title) n.appendChild(el("h4", null, c.title)); var w = el("div");
    c.rows.forEach(function (row) { var d = el("div", "row"); d.appendChild(el("b", null, row[0])); row.slice(1).forEach(function (t) { if (t) d.appendChild(el("span", null, t)); }); w.appendChild(d); });
    n.appendChild(w); return n;
  }

  var CARD = {
    buttons: function (c) {
      var n = el("div", "btns");
      c.items.forEach(function (b) {
        var x = el("button", "chip", b.label); x.type = "button";
        x.addEventListener("click", function () {
          if (b.form) { track("form", { form: b.form }); ask({ op: "form", form: b.form, values: b.values }, null, "Getting the form"); }
          else if (b.do) ask({ op: "do", do: b.do });
          else if (b.say) say(b.say);
        });
        n.appendChild(x);
      });
      return n;
    },
    links: function (c) {
      var n = el("div", "btns");
      c.items.forEach(function (l) { if (!safe(l.url)) return; var a = el("a", "chip", l.label); a.href = l.url; a.target = "_blank"; a.rel = "noopener"; n.appendChild(a); });
      return n;
    },
    list: function (c) { return list(c); },
    steps: function (c) {
      var n = el("div", "card"), o = el("ol", "path"); n.appendChild(el("h4", null, c.title));
      c.steps.forEach(function (s) {
        var li = el("li", s.state), t = el("span", null, s.label + (s.state === "skipped" ? " (no record)" : "")); li.appendChild(t);
        if (s.state === "now") li.setAttribute("aria-current", "step");
        if (s.date) { var d = new Date(s.date + "T00:00:00"); var w = el("time", null, d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })); w.dateTime = s.date; li.appendChild(w); }
        o.appendChild(li);
      });
      n.appendChild(o); return n;
    },
    confirm: function (c) {
      var n = list(c, "pairs"), two = el("div", "two"), yes = el("button", "go", c.button), no = el("button", "no", "Cancel"); yes.type = no.type = "button";
      [[yes, true], [no, false]].forEach(function (p) {
        p[0].addEventListener("click", function () { if (busy) return; yes.disabled = no.disabled = true; if (p[1]) track("confirmed", {}); ask({ op: "confirm", action: c.action, yes: p[1] }, null, p[1] ? "Sending" : "Cancelling"); });
      });
      two.appendChild(yes); two.appendChild(no); n.appendChild(two); return n;
    },
    form: function (c) {
      var n = el("form", "card"); n.noValidate = true; n.appendChild(el("h4", null, c.title));
      c.fields.forEach(function (f) {
        var lab = el("label"), cap = el("span", null, f.label); if (!f.required) cap.appendChild(el("i", null, " (optional)")); lab.appendChild(cap);
        var i;
        if (f.type === "choice") { i = el("select"); i.appendChild(el("option", null, "Choose")).value = ""; f.choices.forEach(function (o) { var x = el("option", null, o[1]); x.value = o[0]; i.appendChild(x); }); if (f.required && f.choices.length === 1) i.value = f.choices[0][0]; }
        else if (f.type === "long") i = el("textarea");
        else { i = el("input"); i.type = { number: "text", date: "date", email: "email", phone: "tel" }[f.type] || "text"; if (f.type === "number") i.inputMode = "decimal"; var ac = { name: "name", company: "organization", email: "email", phone: "tel" }[f.key]; if (ac) i.autocomplete = ac; }
        i.name = f.key; if (f.hint) i.placeholder = f.hint; if (c.values[f.key]) i.value = c.values[f.key]; if (f.required) i.setAttribute("aria-required", "true");
        lab.appendChild(i); n.appendChild(lab);
      });
      if (c.files) { var at = el("button", "chip", "Attach a drawing or list"); at.type = "button"; at.addEventListener("click", function () { pick.click(); }); n.appendChild(at); }
      var bad = el("p", "say bad"); bad.setAttribute("role", "alert"); n.appendChild(bad);
      var b = el("button", "go", "Check my details"); n.appendChild(b);
      n.addEventListener("submit", function (e) {
        e.preventDefault(); var vals = {}, first = null;
        c.fields.forEach(function (f) { var i = n.elements[f.key], v = i.value.trim(), no = (f.required && !v) || (f.type === "email" && v && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)) || (f.type === "number" && v && !(parseFloat(v.replace(/,/g, "")) > 0)); i.classList.toggle("bad", !!no); if (no && !first) first = i; if (v) vals[f.key] = v; });
        if (first) { bad.textContent = "Please fill in the marked boxes."; first.focus(); return; }
        bad.textContent = ""; b.disabled = true;
        ask({ op: "form", form: c.kind, values: vals, files: take() }, function () { n.remove(); }, "Checking").then(function (ok) { if (!ok) b.disabled = false; });
      });
      return n;
    },
    verify: function () {
      var n = el("form", "card code"), h = el("h4", null, "Check your email"), p = el("p", "say", "We'll send a six-digit code to the address you use with us."), i = el("input"), b = el("button", "go", "Send code"), sent = false;
      p.setAttribute("role", "status"); i.type = "email"; i.autocomplete = "email"; i.placeholder = "you@company.com"; i.setAttribute("aria-label", "Email"); n.noValidate = true;
      [h, p, i, b].forEach(function (x) { n.appendChild(x); });
      n.addEventListener("submit", function (e) {
        e.preventDefault(); var v = i.value.trim(); if (!v || b.disabled) return; b.disabled = true; p.classList.remove("bad");
        call(sent ? { op: "code", code: v } : { op: "email", email: v }).then(function (res) {
          b.disabled = false;
          if (!res.ok) { p.textContent = res.error || "That did not work. Please try again."; p.classList.add("bad"); return; }
          if (sent) { n.remove(); (res.messages || []).forEach(show); return; }
          sent = true; p.textContent = "Enter the code we sent to " + v + "."; i.value = ""; i.type = "text"; i.inputMode = "numeric"; i.maxLength = 6; i.autocomplete = "one-time-code"; i.placeholder = "123456"; i.setAttribute("aria-label", "Six-digit code"); b.textContent = "Check code"; i.focus();
        }).catch(function () { b.disabled = false; p.textContent = "No connection just now. Please try again."; p.classList.add("bad"); });
      });
      return n;
    },
  };

  // ---- writing and files ------------------------------------------------------------------------
  function take() { var f = files; files = []; showFiles(); return f; }
  function showFiles() {
    tray.textContent = ""; tray.hidden = !files.length;
    files.forEach(function (f, i) { var s = el("span", null, f.name), x = el("button", null, "\u00D7"); x.type = "button"; x.setAttribute("aria-label", "Remove " + f.name); x.addEventListener("click", function () { files.splice(i, 1); showFiles(); }); s.appendChild(x); tray.appendChild(s); });
  }
  function read(file) {
    return new Promise(function (ok, no) { var r = new FileReader(); r.onload = function () { ok({ name: file.name, data: String(r.result).split(",")[1] || "" }); }; r.onerror = no; r.readAsDataURL(file); });
  }
  function add(chosen) {
    [].forEach.call(chosen, function (f) {
      var total = files.reduce(function (n, x) { return n + x.data.length * 0.75; }, 0);
      if (f.size > MAX || total + f.size > MAX) { note(f.name + ": up to 3 MB fits here. For larger files use www.ordershed.com/upload/"); return; }
      read(f).then(function (x) { files.push(x); showFiles(); }, function () { note(f.name + " could not be read."); });
    });
  }
  function say(text) {
    if (busy) return; var f = take(), before = box.value; if (!text.trim() && !f.length) return;
    box.value = ""; box.style.height = "";
    var shown = (text + (f.length ? "\n[Attached: " + f.map(function (x) { return x.name; }).join(", ") + "]" : "")).trim();
    show({ from: "person", text: shown }); track("asked", {});
    ask({ op: "say", text: text, files: f }, null, f.length ? "Reading your file" : "").then(function (ok) { if (!ok) { files = f; showFiles(); if (!box.value) box.value = before || text; } });
  }

  launch.addEventListener("click", function () { open(); });
  shut.addEventListener("click", close);
  again.addEventListener("click", function () { if (busy) return; keep(KEY, null); started = false; log.textContent = ""; take(); start(); });
  clip.addEventListener("click", function () { pick.click(); });
  pick.addEventListener("change", function () { add(pick.files); pick.value = ""; });
  bar.addEventListener("submit", function (e) { e.preventDefault(); say(box.value); });
  box.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); say(box.value); } });
  box.addEventListener("input", function () { box.style.height = "44px"; box.style.height = Math.min(box.scrollHeight + 4, 120) + "px"; });
  panel.addEventListener("dragover", function (e) { e.preventDefault(); });
  panel.addEventListener("drop", function (e) { e.preventDefault(); if (e.dataTransfer) add(e.dataTransfer.files); });
  panel.addEventListener("keydown", function (e) { e.stopPropagation(); if (e.key === "Escape") close(); });  // Floor's own shortcuts stay quiet while typing here

  // ---- a first word from Osprey, once per visit --------------------------------------------------
  var hint = null;
  function hideHint() { if (hint) { hint.remove(); hint = null; } keep(SEEN, "1"); }
  function firstWord() {
    if (inFloor || keep(SEEN) || root.classList.contains("open")) return;
    var p = location.pathname, text = /^\/(quote|upload)\//.test(p) ? "Not sure what to send? I can check your drawing for missing details."
      : /^\/(sell|apply|for-manufacturers|suppliers)/.test(p) ? "Making parts? I can show you the open jobs and help you join."
      : /^\/(careers|legal|privacy|terms|card-)/.test(p) ? "" : "Need a part made or found? Tell me, or ask where your order is.";
    if (!text) return;
    hint = el("div", "hint"); var b = el("button", null, text), x = el("button", "x", "\u00D7"); b.type = x.type = "button"; x.setAttribute("aria-label", "Dismiss");
    b.addEventListener("click", function () { open(); }); x.addEventListener("click", hideHint); hint.appendChild(b); hint.appendChild(x); root.appendChild(hint);
  }

  function appear() {
    document.body.appendChild(host);
    if (keep(KEY)) {  // the same chat goes on from page to page in this tab
      call({ op: "open" }).then(function (res) { if (res.ok && res.token) { started = true; res.messages.forEach(show); } else keep(KEY, null); }).catch(function () {});
    } else if (!calm) setTimeout(firstWord, 7000);
    window.Osprey = { open: function () { open(); }, say: function (t) { open(true); setTimeout(function () { say(String(t)); }, 900); } };
  }
  function boot() {
    if (keep(ON) === "1") return appear();
    // asked once per visit: is Osprey switched on here? If not, nothing is shown.
    call({ op: "open" }).then(function (res) { if (res.ok) { keep(ON, "1"); appear(); } }).catch(function () {});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
