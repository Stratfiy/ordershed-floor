/** @odoo-module ignore */
// The buyer app: menu, pop-ups, tabs with search, row clicks, upload names and the offer total. No library, no data calls.
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); }, all = function (s, r) { return Array.from((r || document).querySelectorAll(s)); };

  function filter(card) {
    var on = $('button[aria-pressed="true"]', card), tag = on ? on.dataset.tab : "", find = $("input[data-find]", card), text = find ? find.value.trim().toLowerCase() : "", shown = 0;
    all("tbody tr", card).forEach(function (tr) {
      var ok = (!tag || (tr.dataset.tags || "").split(" ").includes(tag)) && (!text || tr.textContent.toLowerCase().includes(text));
      tr.hidden = !ok; if (ok) shown++;
    });
    var none = $("[data-none]", card); if (none) none.hidden = shown > 0;
  }

  function total() {
    var box = $("[data-sum]"); if (!box) return;
    var net = 0, tax = 0, days = 0;
    all(".osa-offer input:checked").forEach(function (i) { net += +i.dataset.net; tax += +i.dataset.tax; days = Math.max(days, +i.dataset.days); });
    var money = new Intl.NumberFormat("en-IN", { style: "currency", currency: box.dataset.currency });
    $("[data-net]", box).textContent = money.format(net); $("[data-tax]", box).textContent = money.format(tax);
    $("[data-total]", box).textContent = money.format(net + tax); $("[data-days]", box).textContent = days + " days";
  }

  document.addEventListener("click", function (e) {
    var t = e.target, hit;
    if (t.closest("[data-osa-menu]")) { document.body.classList.toggle("osa-open"); return; }
    if ((hit = t.closest("[data-open]"))) { e.preventDefault(); show($("#" + hit.dataset.open)); return; }
    if ((hit = t.closest("[data-close]"))) { hit.closest("dialog").close(); return; }
    if (t.matches && t.matches("dialog.osa-dialog")) { t.close(); return; }
    if ((hit = t.closest(".osa-tools button[data-tab]"))) {
      all("button[data-tab]", hit.parentNode).forEach(function (b) { b.setAttribute("aria-pressed", b === hit); }); filter(hit.closest(".osa-card")); return;
    }
    if ((hit = t.closest(".osa-tools button[data-sort]"))) {
      all("button[data-sort]", hit.parentNode).forEach(function (b) { b.setAttribute("aria-pressed", b === hit); });
      var list = $("[data-offers]", hit.closest(".osa-card")), key = hit.dataset.sort;
      all(".osa-offer", list).sort(function (a, b) { return $("input", a).dataset[key] - $("input", b).dataset[key]; }).forEach(function (o) { list.appendChild(o); }); return;
    }
    if (t.closest("a, button, input, label, summary")) return;
    if ((hit = t.closest("tr[data-edit]"))) { edit(hit); return; }
    if ((hit = t.closest("tr[data-href]"))) location.href = hit.dataset.href;
  });

  function show(box) { box.showModal(); var first = $("textarea, input:not([type=hidden]):not([type=file])", box); if (first) first.focus(); }

  function edit(tr) {
    var box = $("#osa-edit"), item = JSON.parse(tr.dataset.edit);
    $("form", box).action = "/my/stock/" + item.id; $("[data-name]", box).textContent = item.name;
    ["qty", "min_qty", "order_qty"].forEach(function (k) { $('[name="' + k + '"]', box).value = item[k]; });
    $('[name="auto"]', box).checked = item.auto; show(box);
  }
  document.addEventListener("keydown", function (e) { if (e.key === "Enter" && e.target.matches && e.target.matches("tr[data-edit]")) edit(e.target); });
  document.addEventListener("input", function (e) { if (e.target.matches("input[data-find]")) filter(e.target.closest(".osa-card")); });
  document.addEventListener("change", function (e) {
    if (e.target.closest(".osa-offer")) total();
    var drop = e.target.closest(".osa-drop");
    if (drop) $("strong", drop).textContent = Array.from(e.target.files).map(function (f) { return f.name; }).join(", ") || "Choose a file";
  });
  ["dragover", "dragleave", "drop"].forEach(function (n) { document.addEventListener(n, function (e) { var d = e.target.closest && e.target.closest(".osa-drop"); if (d) d.classList.toggle("over", n === "dragover"); }); });
  // Decibyl sits in the top bar here, so it never covers a button. It shows only when the chat itself has loaded.
  function decibyl(tries) {
    var host = $("#decibyl-chat"), spot = $("#osa .osa-ask"), launch = host && host.shadowRoot && $(".launch", host.shadowRoot);
    if (!spot) return;
    if (!launch) { if (tries) setTimeout(decibyl, 250, tries - 1); return; }
    var hide = document.createElement("style"); hide.textContent = ".launch,.hint{display:none!important}"; host.shadowRoot.appendChild(hide);
    spot.prepend($("svg", launch).cloneNode(true)); spot.hidden = false;
    spot.addEventListener("click", function () { launch.click(); });
  }
  function start() { decibyl(40); total(); var d = $("dialog[data-now]"); if (d) show(d); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
