/** @odoo-module ignore */
// The supplier app: rows that can be added or removed, parts of a form shown by a tick, file names, and the stock pop-up.
(function () {
  "use strict";
  function row(from) { var r = from.closest("[data-row]"); return r; }
  document.addEventListener("click", function (e) {
    var t = e.target, hit;
    if (!t.closest) return;
    if ((hit = t.closest("[data-add]"))) {
      var box = document.querySelector('[data-rows="' + hit.dataset.add + '"]'), rows = box.querySelectorAll("[data-row]"), copy = rows[rows.length - 1].cloneNode(true);
      copy.querySelectorAll("input").forEach(function (i) { if (i.name === "b_contents") return; i.value = i.name === "m_count" ? 1 : ""; });
      box.appendChild(copy); copy.querySelector("input").focus(); return;
    }
    if ((hit = t.closest("[data-remove]"))) {
      var r = row(hit), all = r.parentNode.querySelectorAll("[data-row]");
      if (all.length > 1) r.remove(); else r.querySelectorAll("input").forEach(function (i) { i.value = i.name === "m_count" ? 1 : ""; });
      return;
    }
    if ((hit = t.closest("[data-stock]"))) {
      var d = document.getElementById("osv-stock"), f = d.querySelector("form");
      f.reset(); f.action = "/my/catalogue/" + hit.dataset.id + "/move";
      d.querySelector("[data-label]").textContent = hit.dataset.label; d.querySelector("[data-now]").textContent = hit.dataset.qty;
      d.showModal(); f.querySelector('[name="qty"]').focus();
    }
  });
  function shows() { document.querySelectorAll("[data-shows]").forEach(function (i) { var box = document.getElementById(i.dataset.shows); if (box) box.hidden = !i.checked; }); }
  document.addEventListener("change", function (e) {
    var t = e.target; if (!t.matches) return;
    if (t.matches("[data-shows]")) shows();
    if (t.matches(".osv-file input[type=file]")) t.closest(".osv-file").querySelector("span").textContent = Array.from(t.files).map(function (f) { return f.name; }).join(", ") || "Choose file";
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", shows); else shows();
})();
