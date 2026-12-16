/* Guided demo for presenting to judges.
   Start: the "Demo tour" button in the header, or open any page with ?tour=1 (?tour=5 jumps to step 5).
   Keys: Right / PageDown / Space = next, Left / PageUp = back, Esc = end (works with a presentation clicker).
   The step number is kept in localStorage, so the tour carries on across the three pages. */
(function () {
  const KEY = "demoTourStep";
  const STEPS = [
    {page: "/officer", target: ".kpis", title: "The traffic center at a glance",
     text: "Six camera locations around the University of Jordan, live. How many cameras are online, which roads have problems, police alerts and the average speed, all updated every few seconds."},
    {page: "/officer", target: "#map", title: "Every junction on one map",
     text: "Green is free flow, yellow is building up, red is congested. The officer sees the whole area at once instead of waiting for a phone call."},
    {page: "/officer", target: "#cams", title: "Real AI on real street video",
     text: "Five cameras show real street video. University St North and South are analysed by YOLO live on this laptop: it finds each vehicle, follows it and measures its speed. Three more real videos were analysed the same way in advance and replay here. Queen Rania St is a 3D simulation for dangerous driving."},
    {page: "/officer", action: () => window.openCamera && openCamera("CAM02"), target: "#camModal .modal-box",
     title: "What the camera sees",
     text: "The live view an officer can open. Every vehicle has a box, an ID and a speed. Faces and number plates are blurred on the device, and nothing is recorded."},
    {page: "/officer", target: "#active",
     title: "Alerts only when a problem lasts",
     text: "A road is reported only after it stays congested, so normal red lights don't flood the officer. Each alert says how long it has lasted and the likely cause: accident, broken light, stopped car or heavy traffic. It is also sent to the officer's phone on Telegram."},
    {page: "/officer", target: "#officersCard", title: "Officers on duty",
     text: "Every officer on shift, with photo, rank, badge number, unit, radio call sign and vehicle. Green means available; blue means already sent to a road, with the instructions they were given."},
    {page: "/officer", action: () => window.openAssign && openAssign(), target: "#assignModal .modal-box",
     title: "Send the nearest officer",
     text: "One click on Assign opens this window for the worst problem. Officers are listed nearest first, with the distance and driving time, free officers on top. The officer is marked as assigned on the map and in the problems list, and is marked free again when the road is clear."},
    {page: "/officer", action: () => window.openCamera && openCamera("CAM03"), target: "#camModal .modal-box",
     title: "Dangerous driving",
     text: "Queen Rania St: a 3D street with scripted events. MASAR catches speeding, weaving, a near miss, a wrong-way driver and a possible crash, and reports each one with the car's colour and speed."},
    {page: "/officer", target: "#incidents",
     title: "Police alerts, ranked by danger",
     text: "Urgent events such as a crash or a wrong-way driver come first, with a sound and a pop-up. Minor ones like harsh braking are logged for the reports."},
    {page: "/officer", target: "#forecast", title: "Officers placed before the jam",
     text: "A model trained on past days predicts tomorrow's worst roads and hours, so officers can be sent there in advance."},
    {page: "/officer", video: "/media/traffic_light_demo.mp4", title: "Smart traffic light",
     text: "Same cars, two lights. Left: today's fixed timer. Right: MASAR gives the longer green to the busier road. In our simulation waiting fell 54% in a shifting rush hour, and an ambulance waited 3.7 s instead of 16.7 s."},
    {page: "/public", target: "#routeResult", title: "For drivers: the fastest way now",
     text: "The public page shows which roads are free and draws the fastest route in blue, along the real streets, avoiding jammed roads. One tap opens it in Google Maps. No video or personal data is shown to the public."},
    {page: "/stats", target: ".kpis", title: "Reports for city planners",
     text: "Every reading is stored, so the city can see peak hours, the most congested roads, the causes of jams and where risky driving happens, by day or by week."},
    {page: "/stats", title: "Cheap, private, ready to pilot",
     text: "About 185 JOD per junction, because it reuses the cameras the city already has, against $8,000 to $60,000 for a commercial system. Video never leaves the device. If a camera fails, the light falls back to its normal timer. Next step: a 10-junction pilot."},
  ];

  const get = () => parseInt(localStorage.getItem(KEY) ?? "-1", 10);
  const set = i => localStorage.setItem(KEY, String(i));

  function el(tag, cls, html) { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }

  let panel, ring;
  function clear() {
    if (ring) ring.remove();
    ring = null;
    document.querySelectorAll(".tour-target").forEach(e => e.classList.remove("tour-target"));
  }
  function end() { set(-1); clear(); if (panel) panel.remove(); panel = null; }

  function go(i) {
    if (i < 0) i = 0;
    if (i >= STEPS.length) return end();
    set(i);
    const s = STEPS[i];
    if (location.pathname !== s.page) { location.href = s.page; return; }   // the next page picks it up
    show(i);
  }

  function show(i) {
    const s = STEPS[i];
    clear();
    try {
      // every step starts with no window open; then the step opens the one it needs
      if (window.closeCamera) closeCamera();
      if (window.closeAssign) closeAssign();
      if (s.action) s.action();
    } catch (e) { /* page not ready - the step still shows */ }
    // highlight the whole card the target sits in
    const t = s.target && document.querySelector(s.target);
    const box = t && (t.closest(".modal-box") || t.closest(".card") || t);
    if (box) {
      box.classList.add("tour-target");
      if (!box.closest(".modal")) box.scrollIntoView({behavior: "smooth", block: "center"});
    }
    if (!panel) {
      panel = el("div", "tour");
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-label", "Demo tour");
      document.body.appendChild(panel);
    }
    panel.classList.toggle("wide", !!s.video);
    panel.innerHTML = "";
    const head = el("div", "tour-head");
    head.appendChild(el("span", "tour-step", `Step ${i + 1} of ${STEPS.length}`));
    const x = el("button", "tour-x", "End tour"); x.onclick = end; head.appendChild(x);
    panel.appendChild(head);
    const bar = el("div", "tour-bar"); bar.appendChild(el("i")).style.width = ((i + 1) / STEPS.length * 100) + "%";
    panel.appendChild(bar);
    panel.appendChild(el("h3", "tour-title")).textContent = s.title;
    if (s.video) {
      const v = el("video");
      v.src = s.video; v.controls = true; v.autoplay = true; v.muted = true; v.playsInline = true;
      panel.appendChild(v);
    }
    panel.appendChild(el("p", "tour-text")).textContent = s.text;
    const nav = el("div", "tour-nav");
    const back = el("button", "btn ghost sm", "Back"); back.disabled = i === 0; back.onclick = () => go(i - 1);
    const next = el("button", "btn sm", i === STEPS.length - 1 ? "Finish" : "Next");
    next.onclick = () => go(i + 1);
    nav.append(back, next);
    panel.appendChild(nav);
    next.focus({preventScroll: true});
  }

  document.addEventListener("keydown", e => {
    const i = get();
    if (i < 0 || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
    if (["ArrowRight", "PageDown", " "].includes(e.key)) { e.preventDefault(); go(i + 1); }
    else if (["ArrowLeft", "PageUp"].includes(e.key)) { e.preventDefault(); go(i - 1); }
    else if (e.key === "Escape" && !document.querySelector(".modal.open")) end();
  });

  window.startTour = () => go(0);

  window.addEventListener("load", () => {
    const t = new URLSearchParams(location.search).get("tour");   // ?tour=1 starts, ?tour=5 jumps to step 5
    if (t !== null) set(Math.min(STEPS.length, Math.max(1, parseInt(t, 10) || 1)) - 1);
    const i = get();
    if (i < 0) return;
    if (STEPS[i].page !== location.pathname) return go(i);
    setTimeout(() => show(i), 1500);   // let the page load its live data first
  });
})();
