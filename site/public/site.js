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
  // interactive YouTube demo player (plays on user click; explicit Play/Pause + Mute/Unmute buttons)
  var demos = document.querySelectorAll(".demo-player[data-yt-id]");
  if (demos.length) {
    var players = [], apiLoaded = false;
    function ytCmd(iframe, fn) {
      if (iframe && iframe.contentWindow) iframe.contentWindow.postMessage(JSON.stringify({ event: "command", func: fn, args: [] }), "*");
    }
    function initDemo(box, idx) {
      var iframe = box.querySelector("iframe"), playBtn = box.querySelector("[data-demo-play]"), muteBtn = box.querySelector("[data-demo-mute]");
      if (!iframe) return;
      if (!iframe.id) iframe.id = "twinie-yt-" + idx;
      var playing = false, muted = false, player = null;
      function syncPlay(on) {
        playing = on;
        if (playBtn) { playBtn.textContent = on ? "Pause demo" : "Play demo"; playBtn.setAttribute("aria-pressed", on ? "true" : "false"); }
      }
      function syncMute(on) {
        muted = on;
        if (muteBtn) { muteBtn.textContent = on ? "Unmute" : "Mute"; muteBtn.setAttribute("aria-pressed", on ? "true" : "false"); }
      }
      if (playBtn) playBtn.addEventListener("click", function () {
        if (player && typeof player.playVideo === "function") { playing ? player.pauseVideo() : player.playVideo(); }
        else { ytCmd(iframe, playing ? "pauseVideo" : "playVideo"); syncPlay(!playing); }
      });
      if (muteBtn) muteBtn.addEventListener("click", function () {
        if (player && typeof player.mute === "function") {
          var m = typeof player.isMuted === "function" ? player.isMuted() : muted;
          m ? player.unMute() : player.mute();
          syncMute(!m);
        } else { ytCmd(iframe, muted ? "unMute" : "mute"); syncMute(!muted); }
      });
      players.push(function () {
        if (!window.YT || !window.YT.Player) return;
        player = new window.YT.Player(iframe.id, {
          events: {
            onReady: function () { if (typeof player.isMuted === "function") syncMute(player.isMuted()); },
            onStateChange: function (e) { syncPlay(e.data === 1); if (typeof player.isMuted === "function") syncMute(player.isMuted()); }
          }
        });
      });
    }
    demos.forEach(initDemo);
    var prevReady = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = function () {
      if (typeof prevReady === "function") prevReady();
      players.forEach(function (fn) { fn(); });
    };
    if (window.YT && window.YT.Player) { players.forEach(function (fn) { fn(); }); }
    else if (!apiLoaded) {
      apiLoaded = true;
      var s = document.createElement("script");
      s.src = "https://www.youtube.com/iframe_api";
      document.head.appendChild(s);
    }
  }
})();
