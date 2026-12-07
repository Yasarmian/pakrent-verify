/* PakRent Verify front-end behaviour. Loaded as an external file (CSP: script-src 'self'). */
(function () {
  "use strict";
  // CSRF header for HTMX requests
  document.body.addEventListener("htmx:configRequest", function (evt) {
    var token = document.querySelector("meta[name=csrf-token]");
    if (token) { evt.detail.headers["X-CSRFToken"] = token.content; }
  });
  // Sidebar toggle on small screens
  document.querySelectorAll("[data-toggle-sidebar]").forEach(function (btn) {
    btn.addEventListener("click", function () { document.getElementById("sidebar").classList.toggle("show"); });
  });
  // Confirmation dialogs for destructive / irreversible actions
  document.addEventListener("submit", function (e) {
    var form = e.target;
    var msg = form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
    form.querySelectorAll("button[type=submit]").forEach(function (b) {
      if (!b.hasAttribute("data-no-disable")) { b.disabled = true; b.classList.add("disabled");
        var sp = document.createElement("span"); sp.className = "spinner-border spinner-border-sm ms-2"; b.appendChild(sp); }
    });
  });
  // Charts: <canvas data-chart="id-of-json-script" data-chart-type="bar">
  if (window.Chart) {
    document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
      var src = document.getElementById(canvas.getAttribute("data-chart"));
      if (!src) { return; }
      var d = JSON.parse(src.textContent);
      var palette = ["#14284b", "#0f766e", "#d97706", "#16a34a", "#dc2626", "#6366f1", "#64748b", "#0891b2"];
      new window.Chart(canvas, {
        type: canvas.getAttribute("data-chart-type") || "bar",
        data: { labels: d.labels, datasets: [{ label: d.label || "", data: d.values,
          backgroundColor: d.labels.map(function (_, i) { return palette[i % palette.length]; }), borderRadius: 4 }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: canvas.getAttribute("data-chart-type") === "doughnut" } },
          scales: canvas.getAttribute("data-chart-type") === "doughnut" ? {} : { y: { beginAtZero: true, ticks: { precision: 0 } } } }
      });
    });
  }
  // Local SHA-256 integrity check (file never leaves the browser)
  var hashInput = document.getElementById("integrity-file");
  if (hashInput) {
    hashInput.addEventListener("change", async function () {
      var out = document.getElementById("integrity-result");
      var expected = (hashInput.getAttribute("data-expected") || "").toLowerCase();
      var file = hashInput.files[0];
      if (!file) { return; }
      if (!window.crypto || !window.crypto.subtle) { out.textContent = "This browser cannot compute hashes."; return; }
      out.className = "alert alert-secondary mt-3"; out.textContent = "Calculating SHA-256 locally...";
      var buf = await file.arrayBuffer();
      var digest = await window.crypto.subtle.digest("SHA-256", buf);
      var hex = Array.from(new Uint8Array(digest)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
      var lookup = hashInput.getAttribute("data-lookup-url");
      if (expected) {
        var match = hex === expected;
        out.className = "alert mt-3 " + (match ? "alert-success" : "alert-danger");
        out.textContent = (match ? "MATCH: this file is identical to the registered document. " :
          "NO MATCH: this file differs from the registered document (it may have been modified). ") + "Computed: " + hex;
      } else if (lookup) {
        var token = document.querySelector("meta[name=csrf-token]").content;
        var resp = await fetch(lookup, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": token },
          body: JSON.stringify({ sha256: hex }) });
        var data = await resp.json();
        out.className = "alert mt-3 " + (data.match ? "alert-success" : "alert-danger");
        out.textContent = data.message + " Computed: " + hex;
      }
    });
  }
  // Progress bars: <div class="progress-bar" data-width="40">
  document.querySelectorAll("[data-width]").forEach(function (el) { el.style.width = el.getAttribute("data-width") + "%"; });
  // Signature pad (optional drawn signature image)
  var pad = document.getElementById("signature-pad");
  if (pad) {
    var ctx = pad.getContext("2d"), drawing = false;
    ctx.lineWidth = 2; ctx.strokeStyle = "#14284b";
    function pos(e) { var r = pad.getBoundingClientRect(); var t = e.touches ? e.touches[0] : e; return [t.clientX - r.left, t.clientY - r.top]; }
    function start(e) { drawing = true; var p = pos(e); ctx.beginPath(); ctx.moveTo(p[0], p[1]); e.preventDefault(); }
    function move(e) { if (!drawing) { return; } var p = pos(e); ctx.lineTo(p[0], p[1]); ctx.stroke(); e.preventDefault(); }
    function end() { drawing = false; document.getElementById("id_signature_data").value = pad.toDataURL("image/png"); }
    ["mousedown", "touchstart"].forEach(function (n) { pad.addEventListener(n, start); });
    ["mousemove", "touchmove"].forEach(function (n) { pad.addEventListener(n, move); });
    ["mouseup", "mouseleave", "touchend"].forEach(function (n) { pad.addEventListener(n, end); });
    var clear = document.getElementById("signature-clear");
    if (clear) { clear.addEventListener("click", function () { ctx.clearRect(0, 0, pad.width, pad.height); document.getElementById("id_signature_data").value = ""; }); }
  }
})();
