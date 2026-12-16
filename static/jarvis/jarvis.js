/*
 * Jarvis — avatar animado + chat flotante. Un <script> y listo:
 *   <script src="https://jarvis.../static/jarvis/jarvis.js" defer
 *           data-endpoint="/chatbot/procesar/"      (POST del propio sistema; devuelve HTML)
 *           data-nombre="Jarvis" data-saludo="¿En qué te ayudo?"></script>
 * El endpoint recibe el campo "mensaje" (+ cookie CSRF de Django) y responde un fragmento HTML.
 * Estados del avatar: reposo (respira), pensando (gira), hablando (late). Respeta prefers-reduced-motion.
 */
(function () {
  var tag = document.currentScript;
  var cfg = {
    endpoint: tag.dataset.endpoint,
    nombre: tag.dataset.nombre || "Jarvis",
    saludo: tag.dataset.saludo || "¡Hola! Soy Jarvis. ¿En qué te ayudo?",
    color: tag.dataset.color || "#D97757",
  };
  if (!cfg.endpoint) return console.error("Jarvis: falta data-endpoint");

  var RAYOS = 12;
  function avatar(clase) {
    var s = '<svg class="jv-av ' + (clase || "") + '" viewBox="-20 -20 40 40" aria-hidden="true"><g class="jv-giro">';
    for (var i = 0; i < RAYOS; i++) {
      var largo = i % 2 ? 11 : 15; // rayos alternados: silueta orgánica
      s += '<g transform="rotate(' + i * (360 / RAYOS) + ')"><rect class="jv-rayo" style="animation-delay:' +
        (i * 0.12).toFixed(2) + 's" x="-1.7" y="-' + (largo + 3) + '" width="3.4" height="' + largo + '" rx="1.7"/></g>';
    }
    return s + "</g></svg>";
  }

  var css = ".jv-av{width:100%;height:100%;display:block;fill:" + cfg.color + "}" +
    ".jv-rayo{transform-box:fill-box;transform-origin:50% 100%;animation:jv-resp 3.2s ease-in-out infinite}" +
    ".jv-giro{transform-origin:0 0;animation:jv-gira 40s linear infinite}" +
    "[data-estado=pensando] .jv-giro{animation-duration:2.4s}" +
    "[data-estado=pensando] .jv-rayo{animation-duration:.9s}" +
    "[data-estado=hablando] .jv-rayo{animation-duration:.5s}" +
    "@keyframes jv-resp{0%,100%{transform:scaleY(.72)}50%{transform:scaleY(1.08)}}" +
    "@keyframes jv-gira{to{transform:rotate(360deg)}}" +
    "@keyframes jv-sube{from{opacity:0;transform:translateY(12px) scale(.97)}}" +
    "#jv-boton{position:fixed;right:20px;bottom:20px;z-index:9998;width:60px;height:60px;padding:11px;border:0;border-radius:50%;" +
    "background:#fff;box-shadow:0 6px 24px rgba(0,0,0,.18);cursor:pointer;transition:transform .2s}" +
    "#jv-boton:hover{transform:scale(1.07)}#jv-boton:focus-visible,#jv-form button:focus-visible,#jv-cerrar:focus-visible{outline:3px solid " + cfg.color + ";outline-offset:2px}" +
    "#jv-panel{position:fixed;right:20px;bottom:92px;z-index:9999;width:min(380px,calc(100vw - 24px));height:min(520px,calc(100vh - 120px));" +
    "display:none;flex-direction:column;background:#fff;color:#1f2937;border-radius:20px;overflow:hidden;box-shadow:0 12px 48px rgba(0,0,0,.25);font:14px system-ui,sans-serif}" +
    "#jv-panel.jv-abierto{display:flex;animation:jv-sube .25s ease-out}" +
    "#jv-cab{display:flex;align-items:center;gap:10px;padding:12px 14px;background:#faf6f2;border-bottom:1px solid #eee}" +
    "#jv-cab .jv-mini{width:30px;height:30px}#jv-cab strong{flex:1;font-size:15px}" +
    "#jv-cerrar{border:0;background:none;font-size:18px;cursor:pointer;color:#6b7280;border-radius:8px;padding:4px 8px}" +
    "#jv-msgs{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}" +
    ".jv-bot{background:#f3f4f6;padding:10px 12px;border-radius:14px 14px 14px 4px;max-width:90%}" +
    "#jv-form{display:flex;gap:8px;padding:10px;border-top:1px solid #eee}" +
    "#jv-form input{flex:1;padding:10px 12px;border:1px solid #d1d5db;border-radius:12px;font:inherit}" +
    "#jv-form button{border:0;border-radius:12px;padding:0 16px;background:" + cfg.color + ";color:#fff;font-weight:600;cursor:pointer}" +
    "#jv-form button:disabled{opacity:.5;cursor:default}" +
    "@media (prefers-reduced-motion:reduce){.jv-rayo,.jv-giro,#jv-panel.jv-abierto{animation:none}}";

  var st = document.createElement("style");
  st.textContent = css;
  document.head.appendChild(st);

  var root = document.createElement("div");
  root.innerHTML =
    '<button id="jv-boton" type="button" aria-label="Abrir ' + cfg.nombre + '" aria-expanded="false" data-estado="reposo">' + avatar() + "</button>" +
    '<section id="jv-panel" role="dialog" aria-label="' + cfg.nombre + '">' +
    '<header id="jv-cab"><span class="jv-mini" data-estado="reposo">' + avatar("jv-mini") + "</span><strong>" + cfg.nombre +
    '</strong><button id="jv-cerrar" type="button" aria-label="Cerrar">✕</button></header>' +
    '<div id="jv-msgs" aria-live="polite"></div>' +
    '<form id="jv-form"><input name="mensaje" autocomplete="off" required maxlength="1000" placeholder="Escribí tu pedido…" aria-label="Mensaje">' +
    '<button type="submit">Enviar</button></form></section>';
  document.body.appendChild(root);

  var $ = function (id) { return document.getElementById(id); };
  var boton = $("jv-boton"), panel = $("jv-panel"), msgs = $("jv-msgs"), form = $("jv-form");
  var estados = [boton, panel.querySelector(".jv-mini")];
  function estado(e) { estados.forEach(function (n) { n.dataset.estado = e; }); }

  function burbujaBot(html) {
    var d = document.createElement("div");
    d.className = "jv-bot";
    d.innerHTML = html;
    msgs.appendChild(d);
    msgs.scrollTop = msgs.scrollHeight;
    return d;
  }
  function toggle(abrir) {
    panel.classList.toggle("jv-abierto", abrir);
    boton.setAttribute("aria-expanded", abrir);
    if (abrir) { if (!msgs.children.length) burbujaBot(cfg.saludo); form.mensaje.focus(); }
  }
  function cookie(n) { var m = document.cookie.match("(^|;)\\s*" + n + "=([^;]*)"); return m ? decodeURIComponent(m[2]) : ""; }

  boton.onclick = function () { toggle(!panel.classList.contains("jv-abierto")); };
  $("jv-cerrar").onclick = function () { toggle(false); boton.focus(); };
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && panel.classList.contains("jv-abierto")) toggle(false); });

  form.onsubmit = function (ev) {
    ev.preventDefault();
    var btn = form.querySelector("button"), datos = new FormData(form);
    form.mensaje.value = "";
    btn.disabled = true;
    estado("pensando");
    var espera = burbujaBot("Pensando…");
    fetch(cfg.endpoint, { method: "POST", body: datos, credentials: "same-origin", headers: { "X-CSRFToken": cookie("csrftoken") } })
      .then(function (r) { if (!r.ok) throw 0; return r.text(); })
      .then(function (html) { espera.remove(); var t = document.createElement("div"); t.innerHTML = html; msgs.appendChild(t); estado("hablando"); })
      .catch(function () { espera.textContent = "No pude responder ahora. Probá de nuevo en un momento."; })
      .then(function () { msgs.scrollTop = msgs.scrollHeight; btn.disabled = false; setTimeout(function () { estado("reposo"); }, 1800); });
  };
})();
