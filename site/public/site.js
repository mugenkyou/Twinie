(function () {
  var base = document.body.dataset.base || "", docs = document.body.dataset.docs || "";
  document.querySelectorAll(".copy").forEach(function (b) {
    b.addEventListener("click", function () {
      var t = b.parentElement.querySelector("code").innerText.replace(/^\$ /gm, "");
      var done = function (m) { b.textContent = m; setTimeout(function () { b.textContent = "Copy"; }, 1400); };
      if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { done("Copied"); }, function () { done("Press Ctrl+C"); }); else done("Press Ctrl+C");
    });
  });
  var menu = document.querySelector(".menu"), nav = document.getElementById("topnav");
  if (menu) menu.addEventListener("click", function () { var o = nav.classList.toggle("open"); menu.setAttribute("aria-expanded", o); });
  if (nav) nav.addEventListener("click", function (e) { if (e.target.tagName === "A") nav.classList.remove("open"); });
  var side = document.getElementById("side"), st = document.querySelector(".side-toggle");
  if (st && side) st.addEventListener("click", function () { var o = side.classList.toggle("open"); st.setAttribute("aria-expanded", o); });
  var q = document.getElementById("q"), res = document.getElementById("results"), idx = window.SEARCH_INDEX || [];
  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  if (q) q.addEventListener("input", function () {
    var terms = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) { res.hidden = true; return; }
    var hits = idx.map(function (p) {
      var t = p.title.toLowerCase(), x = p.text.toLowerCase(), s = 0;
      for (var i = 0; i < terms.length; i++) {
        var a = t.indexOf(terms[i]) >= 0, b = x.indexOf(terms[i]);
        if (!a && b < 0) return null;
        s += (a ? 10 : 0) + (b >= 0 ? 1 : 0);
      }
      var at = x.indexOf(terms[0]);
      return { p: p, s: s, snip: at >= 0 ? p.text.slice(Math.max(0, at - 40), at + 90) : "" };
    }).filter(Boolean).sort(function (a, b) { return b.s - a.s; }).slice(0, 8);
    res.innerHTML = hits.length ? hits.map(function (h) {
      return '<li><a href="' + docs + h.p.slug + '.html">' + esc(h.p.title) + "<small>" + esc(h.p.section) + (h.snip ? " · …" + esc(h.snip) + "…" : "") + "</small></a></li>";
    }).join("") : "<li><a>No results</a></li>";
    res.hidden = false;
  });
  document.addEventListener("click", function (e) { if (!e.target.closest(".search")) res.hidden = true; });
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  if ("IntersectionObserver" in window) {
    var links = document.querySelectorAll(".toc a");
    if (links.length) {
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (e) { if (e.isIntersecting) links.forEach(function (l) { l.classList.toggle("on", l.getAttribute("href") === "#" + e.target.id); }); });
      }, { rootMargin: "-70px 0px -70% 0px" });
      document.querySelectorAll("article h2[id],article h3[id]").forEach(function (h) { io.observe(h); });
    }
    if (!reduce) {
      var rv = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); rv.unobserve(e.target); } }); }, { threshold: .08 });
      document.querySelectorAll(".land .sec, .land .final").forEach(function (s) {
        if (s.getBoundingClientRect().top > innerHeight) { s.classList.add("reveal"); rv.observe(s); }
      });
    }
  }
  // landing nav: highlight section in view
  var tn = document.querySelectorAll(".land .topnav a[href^='index.html#']");
  if (tn.length && "IntersectionObserver" in window) {
    var map = { product: "product", how: "how", science: "science" };
    var so = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) tn.forEach(function (a) { a.toggleAttribute("aria-current", a.getAttribute("href").split("#")[1] === e.target.id || (e.target.id === "showcase" && a.getAttribute("href").endsWith("#product"))); }); });
    }, { rootMargin: "-40% 0px -55% 0px" });
    document.querySelectorAll(".land section[id]").forEach(function (s) { so.observe(s); });
  }
  // interactive local HTML5 demo video player (plays on user click; explicit Play/Pause + Mute/Unmute buttons)
  document.querySelectorAll(".demo-player").forEach(function (box) {
    var video = box.querySelector("video"), playBtn = box.querySelector("[data-demo-play]"), muteBtn = box.querySelector("[data-demo-mute]");
    if (!video) return;
    function syncPlay() {
      var on = !video.paused && !video.ended;
      if (playBtn) { playBtn.textContent = on ? "Pause demo" : "Play demo"; playBtn.setAttribute("aria-pressed", on ? "true" : "false"); }
    }
    function syncMute() {
      var m = video.muted;
      if (muteBtn) { muteBtn.textContent = m ? "Unmute" : "Mute"; muteBtn.setAttribute("aria-pressed", m ? "true" : "false"); }
    }
    if (playBtn) playBtn.addEventListener("click", function () {
      if (video.paused || video.ended) { video.play().catch(function () {}); } else { video.pause(); }
    });
    if (muteBtn) muteBtn.addEventListener("click", function () {
      video.muted = !video.muted;
      syncMute();
    });
    video.addEventListener("play", syncPlay);
    video.addEventListener("pause", syncPlay);
    video.addEventListener("ended", syncPlay);
    video.addEventListener("volumechange", syncMute);
    syncPlay();
    syncMute();
  });
})();
