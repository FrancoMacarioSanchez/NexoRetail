/* Opiniones de los usuarios: un panel chico que aparece cada tanto, abajo, y no frena lo que se está haciendo.
   Este archivo es el mismo en todos los SaaS: se edita en CoreXit sdk/opiniones/ y se copia (ver su LEEME.md).
   - No aparece mientras se escribe, con un diálogo abierto ni en las pantallas de `evitar`. No toma el foco ni suena.
   - Si nadie lo toca en un minuto se va solo. A quién le toca y cada cuánto lo decide el Hub.
   En una plantilla:  <script src="opiniones.js" defer data-url="/opiniones/" data-csrf="…" data-usuario="7"></script>
   En React:          import './opiniones.js'  y  window.corexOpiniones({ url, csrf: () => …, usuario }) → función para sacarlo */
(function () {
  'use strict';
  var PASO = 5, VISIBLE = 60, ANTES = 60;      // segundos: cada cuánto cuenta, cuánto queda a la vista, uso del día antes de preguntar
  var ESCRIBE = 'input,textarea,select,[contenteditable=""],[contenteditable="true"]';
  var DIALOGO = '.cookie-banner,dialog[open],[role="dialog"],[role="alertdialog"],[aria-modal="true"]';
  var TEXTOS = {
    es: { caras: ['Muy mal', 'Mal', 'Más o menos', 'Bien', 'Muy bien'], de: ' de 5: ', bien: '¿Qué es lo que más te sirve? (opcional)', mal: '¿Qué mejorarías? (opcional)', enviar: 'Enviar opinión',
      cerrar: 'Cerrar sin opinar', lee: 'La lee el equipo de CoreX, con tu usuario.', gracias: '¡Gracias por tu opinión!', luego: '¡Gracias! Tu opinión sale apenas vuelva la conexión.' },
    en: { caras: ['Very badly', 'Badly', 'So-so', 'Well', 'Very well'], de: ' out of 5: ', bien: 'What helps you the most? (optional)', mal: 'What would you improve? (optional)', enviar: 'Send feedback',
      cerrar: 'Close without answering', lee: 'The CoreX team reads it, along with your username.', gracias: 'Thanks for your feedback!', luego: 'Thanks! We’ll send it as soon as you’re back online.', pregunta: 'How well is {app} working for you?' },
    pt: { caras: ['Muito mal', 'Mal', 'Mais ou menos', 'Bem', 'Muito bem'], de: ' de 5: ', bien: 'O que mais ajuda você? (opcional)', mal: 'O que você melhoraria? (opcional)', enviar: 'Enviar opinião',
      cerrar: 'Fechar sem opinar', lee: 'A equipe da CoreX lê, com o seu usuário.', gracias: 'Obrigado pela sua opinião!', luego: 'Obrigado! Enviamos assim que a conexão voltar.', pregunta: 'O quanto o {app} está funcionando bem para você?' }
  };
  var CSS = ':host{all:initial}' +
    '.p{position:fixed;z-index:var(--cxo-z);right:16px;bottom:calc(var(--cxo-abajo) + env(safe-area-inset-bottom,0px));width:min(360px,calc(100vw - 24px));box-sizing:border-box;padding:12px 14px 14px;display:grid;gap:10px;' +
    'font:400 15px/1.4 var(--cxo-letra);color:var(--cxo-texto);background:var(--cxo-fondo);border:1px solid var(--cxo-linea);border-radius:16px;box-shadow:0 12px 36px rgba(0,0,0,.2);animation:entra .3s cubic-bezier(.2,.9,.25,1)}' +
    '*{box-sizing:border-box}' +
    '@keyframes entra{from{opacity:0;transform:translateY(16px)}}' +
    '.t{display:flex;align-items:flex-start;gap:8px}.t b{flex:1;padding-top:9px;font-weight:600;line-height:1.3}' +
    'button{font:inherit;color:inherit;cursor:pointer;border:0;background:none}' +
    '.x{flex:none;width:44px;height:44px;margin:-4px -8px 0 0;border-radius:12px;font-size:20px;line-height:1;opacity:.7}.x:hover{opacity:1}' +
    'fieldset{border:0;margin:0;padding:0;display:flex}legend,.o{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}' +
    '.e{flex:1;position:relative;height:46px;display:grid;place-items:center;border-radius:12px;cursor:pointer}' +
    '.e input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:pointer}' +
    '.e svg{width:30px;height:30px;fill:none;stroke:var(--cxo-texto);stroke-opacity:.45;stroke-width:1.7;stroke-linejoin:round;transition:transform .15s}' +
    '.e.si svg{fill:#f5a300;stroke:#f5a300;stroke-opacity:1}.e:active svg{transform:scale(.88)}' +
    '.e:has(:focus-visible),button:focus-visible,textarea:focus-visible{outline:2px solid var(--cxo-acento);outline-offset:1px}' +
    '.c{display:grid;gap:10px}.c[hidden]{display:none}label.q{display:grid;gap:5px;font-size:14px}' +
    'textarea{width:100%;font:inherit;font-size:16px;color:inherit;background:transparent;border:1px solid var(--cxo-linea);border-radius:10px;padding:8px 10px;resize:vertical;min-height:64px}' +
    '.b{min-height:44px;border-radius:12px;font-weight:600;background:var(--cxo-acento);color:var(--cxo-sobre)}' +
    'small{font-size:12.5px;opacity:.72}.g{margin:0;padding:6px 0;font-weight:600}' +
    '@media(max-width:900px){.p{bottom:calc(var(--cxo-movil) + env(safe-area-inset-bottom,0px))}}' +
    '@media(max-width:480px){.p{left:12px;right:12px;width:auto}}' +
    '@media(prefers-reduced-motion:reduce){.p{animation:none}.e svg{transition:none}}';
  var ESTRELLA = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.2l2.7 5.6 6.1.8-4.500 4.300 1.100 6.100L12 17.100 6.600 20l1.100-6.100L3.200 9.600l6.100-.8z"/></svg>';
  var parar = null;

  function hoy() { var d = new Date(); return d.getFullYear() + '-' + (d.getMonth() + 1) + '-' + d.getDate(); }
  function azar() { return Date.now().toString(36) + '-' + Array.from(crypto.getRandomValues(new Uint8Array(12)), function (b) { return b.toString(16).padStart(2, '0'); }).join(''); }
  function nodo(tipo, clase, texto) { var n = document.createElement(tipo); if (clase) n.className = clase; if (texto) n.textContent = texto; return n; }
  function aLaVista(sel) { return Array.prototype.some.call(document.querySelectorAll(sel), function (n) { return n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden'; }); }

  window.corexOpiniones = function (cfg) {
    if (parar) parar();
    var CLAVE = 'corex.opinion.' + cfg.usuario, T = TEXTOS[cfg.idioma] || TEXTOS.es;
    var evitar = cfg.evitar ? new RegExp(cfg.evitar) : null, tema = cfg.tema || {};
    var casa = null, raiz = null, usando = false, ocupado = false, enviando = false, adios = 0;

    function leer() { try { return JSON.parse(localStorage.getItem(CLAVE)) || {}; } catch (e) { return {}; } }
    function cambiar(f) { var e = leer(); f(e); try { localStorage.setItem(CLAVE, JSON.stringify(e)); } catch (x) { /* sin almacenamiento no se pregunta */ } return e; }
    function tapado() { return (evitar && evitar.test(location.pathname)) || aLaVista(DIALOGO); }
    function escribiendo() { var a = document.activeElement; return !!(a && a !== casa && a.matches && a.matches(ESCRIBE)); }

    function pedir(metodo, url, cuerpo) {
      var h = { Accept: 'application/json' };
      if (cuerpo) { h['Content-Type'] = 'application/json'; var c = typeof cfg.csrf === 'function' ? cfg.csrf() : cfg.csrf; if (c) h['X-CSRFToken'] = c; }
      return Promise.resolve(cfg.cabeceras ? cfg.cabeceras() : null).then(function (m) {
        return fetch(url, { method: metodo, credentials: 'same-origin', headers: Object.assign(h, m || {}), body: cuerpo ? JSON.stringify(cuerpo) : undefined });
      });
    }

    // Lo contestado queda guardado hasta que el servidor confirma: ni un corte ni cambiar de página lo pierden
    function despachar() {
      var p = (leer().salida || [])[0];
      if (!p || enviando || !navigator.onLine) return Promise.resolve(false);
      enviando = true;
      return pedir('POST', cfg.url, p).then(function (r) { return r.ok || r.status === 400; }, function () { return false; }).then(function (listo) {
        enviando = false;
        if (listo) cambiar(function (e) { e.salida = (e.salida || []).filter(function (o) { return o.referencia !== p.referencia; }); });
        return listo;
      });
    }
    function responder(puntaje, comentario) {
      cambiar(function (e) {
        if (!e.abierta) return;
        e.salida = (e.salida || []).concat({ clave: e.abierta.clave, pregunta: e.abierta.texto, puntaje: puntaje, comentario: comentario || '', pantalla: location.pathname.slice(0, 200), referencia: e.abierta.referencia }).slice(-5);
        delete e.abierta;
      });
      return despachar();
    }
    function sacar() { if (casa) casa.remove(); casa = raiz = null; usando = false; }
    function cerrar() { sacar(); responder(null); }

    function mostrar(abierta) {
      casa = nodo('div');
      casa.setAttribute('data-corex-opiniones', '');
      raiz = casa.attachShadow({ mode: 'open' });
      var estilo = nodo('style'); estilo.textContent = CSS; raiz.appendChild(estilo);
      var p = nodo('section', 'p');
      var abajo = cfg.abajo === undefined ? 16 : cfg.abajo;
      // Con prefijo propio: si la app también tiene un --fondo o un --texto, no se pisan
      var v = { '--cxo-z': cfg.z || 40, '--cxo-abajo': abajo + 'px', '--cxo-movil': (cfg.abajoMovil === undefined ? abajo : cfg.abajoMovil) + 'px', '--cxo-fondo': tema.fondo || '#fff', '--cxo-texto': tema.texto || '#1b1d22', '--cxo-linea': tema.linea || 'rgba(120,125,140,.3)', '--cxo-acento': tema.acento || '#2f5bea', '--cxo-sobre': tema.sobre || '#fff', '--cxo-letra': tema.letra || 'system-ui,sans-serif' };
      Object.keys(v).forEach(function (k) { p.style.setProperty(k, v[k]); });
      var texto = T.pregunta && abierta.app ? T.pregunta.replace('{app}', abierta.app) : abierta.texto;
      p.setAttribute('role', 'region'); p.setAttribute('aria-label', texto);
      var t = nodo('div', 't'), x = nodo('button', 'x', '✕');
      x.type = 'button'; x.setAttribute('aria-label', T.cerrar); x.onclick = cerrar;
      t.append(nodo('b', '', texto), x);
      var f = nodo('fieldset'); f.appendChild(nodo('legend', '', texto));
      var c = nodo('div', 'c'); c.hidden = true;
      var q = nodo('label', 'q'), qt = nodo('span'), area = nodo('textarea');
      area.maxLength = 1000; area.rows = 2; area.value = abierta.comentario || '';
      area.oninput = function () { cambiar(function (e) { if (e.abierta) e.abierta.comentario = area.value; }); };
      q.append(qt, area);
      var b = nodo('button', 'b', T.enviar); b.type = 'button';
      c.append(q, b, nodo('small', '', cfg.lee || T.lee));
      var puntaje = 0, estrellas = T.caras.map(function (cara, i) {
        var l = nodo('label', 'e'), r = nodo('input'); l.innerHTML = ESTRELLA;
        r.type = 'radio'; r.name = 'puntaje'; r.setAttribute('aria-label', (i + 1) + T.de + cara); r.onchange = function () { elegir(i + 1); };
        l.appendChild(r); f.appendChild(l); return l;
      });
      function elegir(n) {
        puntaje = n; usando = true;
        estrellas.forEach(function (l, i) { l.classList.toggle('si', i < n); if (i === n - 1) l.lastChild.checked = true; });
        qt.textContent = n >= 4 ? T.bien : T.mal; c.hidden = false;
        cambiar(function (e) { if (e.abierta) e.abierta.puntaje = n; });
      }
      b.onclick = function () {
        b.disabled = true;
        responder(puntaje, area.value).then(function (ok) {
          var g = nodo('p', 'g'); g.setAttribute('role', 'status'); p.replaceChildren(g);
          g.textContent = ok ? T.gracias : T.luego;
          adios = setTimeout(sacar, 4000);
        });
      };
      p.append(t, f, c);
      p.addEventListener('focusin', function () { usando = true; });
      p.addEventListener('pointerenter', function () { usando = true; });
      p.addEventListener('pointerleave', function () { usando = !!puntaje; });
      // Los atajos de teclado de la app no tienen que saltar por lo que se escribe acá
      ['keydown', 'keyup', 'keypress'].forEach(function (n) { p.addEventListener(n, function (e) { if (n === 'keydown' && e.key === 'Escape') cerrar(); e.stopPropagation(); }); });
      raiz.appendChild(p); document.body.appendChild(casa);
      if (abierta.puntaje) elegir(abierta.puntaje);
    }

    function paso() {
      if (document.visibilityState !== 'visible') return;
      var dia = hoy();
      var e = cambiar(function (s) {
        s.uso = (s.uso || 0) + PASO;
        if (s.dia !== dia) { s.dia = dia; s.deHoy = 0; }
        s.deHoy += PASO;
        if (casa && s.abierta && !usando) s.abierta.vista = (s.abierta.vista || 0) + PASO;
      });
      if (e.deHoy % 60 === 0) despachar();
      if (e.abierta) {
        if (casa && tapado()) sacar();
        else if (casa && !usando && e.abierta.vista >= VISIBLE) cerrar();
        else if (!casa && !tapado() && !escribiendo()) mostrar(e.abierta);
        return;
      }
      if (casa && !raiz.querySelector('.g')) sacar();      // se contestó en otra pestaña
      if (casa || ocupado || e.visto === dia || e.deHoy < ANTES || !navigator.onLine || tapado() || escribiendo()) return;
      cambiar(function (s) { s.visto = dia; });      // como mucho una consulta por día
      ocupado = true;
      pedir('GET', cfg.url + '?minutos=' + Math.floor(e.uso / 60)).then(function (r) { return r.ok ? r.json() : {}; }).then(function (r) {
        if (r.pregunta && reloj) cambiar(function (s) { s.abierta = { clave: r.pregunta.clave, texto: r.pregunta.texto, app: r.pregunta.app, referencia: azar() }; });
      }).catch(function () { /* otro día */ }).then(function () { ocupado = false; });
    }

    var reloj = setInterval(paso, PASO * 1000);
    var guardada = leer().abierta;
    if (guardada && !tapado()) mostrar(guardada);      // en las apps de páginas, sigue donde estaba al cambiar de pantalla
    parar = function () { clearInterval(reloj); reloj = null; clearTimeout(adios); sacar(); parar = null; };
    return parar;
  };

  var s = document.currentScript, d = s && s.dataset;
  if (d && d.url && d.usuario) {
    window.corexOpiniones({ url: d.url, csrf: d.csrf, usuario: d.usuario, evitar: d.evitar, abajo: d.abajo ? +d.abajo : undefined, abajoMovil: d.abajoMovil ? +d.abajoMovil : undefined, z: d.z, lee: d.lee,
      tema: { fondo: d.fondo, texto: d.texto, linea: d.linea, acento: d.acento, sobre: d.sobre, letra: d.letra } });
  }
})();
