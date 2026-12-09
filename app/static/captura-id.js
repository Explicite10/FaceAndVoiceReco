// Captura guiada de la identificacion (INE, pasaporte o licencia de conducir).
//
// La persona elige el documento, la camara trasera se abre con un marco del tamano
// del documento (vertical u horizontal) y el boton "Tomar foto" solo se activa
// cuando la imagen sirve: con luz, enfocada, quieta, con la identificacion dentro
// del marco y sin reflejo sobre la foto de la cara. Se guarda solo lo que hay
// dentro del marco, en buena resolucion.
//
// Todo el analisis corre en el navegador sobre una copia chica del cuadro (unas
// 5 veces por segundo): no sube nada mientras se encuadra.
//
// Uso: CapturaId.montar({ inputId: "idFile", contenedor: elemento, textoPaso: elemento })
//      CapturaId.tipo("idFile")  -> "ine" | "pasaporte" | "licencia"
(function () {
  "use strict";

  // Proporcion ancho/alto del frente y zona donde va la foto de la cara (relativa al marco).
  // ID-1 (INE, licencias): 85.6 x 54 mm. Pasaporte (hoja de datos, ID-3): 125 x 88 mm.
  const DOCUMENTOS = {
    ine: {
      nombre: "INE", largo: "credencial para votar (INE)", proporcion: 85.6 / 54,
      cara: { x: 0.04, y: 0.2, w: 0.3, h: 0.66 },
      consejo: "Frente de la credencial, con la foto a la izquierda.",
    },
    pasaporte: {
      nombre: "Pasaporte", largo: "pasaporte", proporcion: 125 / 88,
      cara: { x: 0.03, y: 0.18, w: 0.33, h: 0.7 },
      consejo: "Abre el pasaporte en la hoja de la foto y ponla completa en el marco.",
    },
    licencia: {
      nombre: "Licencia", largo: "licencia de conducir", proporcion: 54 / 85.6, girable: true,
      // Vertical: la foto suele ir arriba. Horizontal: a la izquierda.
      cara: { x: 0.18, y: 0.1, w: 0.64, h: 0.48 },
      caraHorizontal: { x: 0.04, y: 0.16, w: 0.34, h: 0.72 },
      consejo: "Frente de la licencia. Si tu licencia es horizontal, gira el marco.",
    },
  };

  // Umbrales sobre la copia chica del marco (unos 360 px de ancho).
  const MUESTRA_ANCHO = 360;
  const BRILLO_MIN = 70, BRILLO_MAX = 215;
  const NITIDEZ_MIN = 55;          // varianza del laplaciano (un poco de temblor la baja)
  // Diferencia media entre cuadros (0-255). Tolera el temblor normal de la mano: solo
  // avisa con movimiento claro y sostenido (dos revisiones seguidas, ~0.4 s).
  const MOVIMIENTO_MAX = 16;
  const MOVIMIENTO_SEGUIDAS = 2;
  const REFLEJO_CARA_MAX = 0.012;  // fraccion de pixeles quemados sobre la foto de la cara
  const REFLEJO_TOTAL_MAX = 0.045; // fraccion de pixeles quemados en toda la identificacion
  const BORDES_MIN = 2;            // lados del marco donde se ve el borde de la identificacion
  const ESTABLE_MS = 500;          // tiempo con todo bien antes de activar el boton
  const RESPALDO_MS = 15000;       // si nunca queda perfecto, se permite tomarla igual
  const ANALISIS_MS = 200;

  const $c = (tag, clase, html) => {
    const el = document.createElement(tag);
    if (clase) el.className = clase;
    if (html != null) el.innerHTML = html;
    return el;
  };

  const ICONOS = {
    ine: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="20" height="14" rx="2"/><circle cx="8" cy="12" r="2"/><path d="M14 10h4M14 14h4"/></svg>',
    pasaporte: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="2" width="14" height="20" rx="2"/><circle cx="12" cy="10" r="3"/><path d="M9 17h6"/></svg>',
    licencia: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="2" width="12" height="20" rx="2"/><circle cx="12" cy="8" r="2.5"/><path d="M9 14h6M9 17h6"/></svg>',
    camara: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/></svg>',
    girar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>',
    cerrar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    aviso: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>',
  };

  const estado = {};  // por inputId: { tipo, vertical }

  function proporcion(e) {
    const d = DOCUMENTOS[e.tipo];
    if (!d.girable) return d.proporcion;
    return e.vertical ? d.proporcion : 1 / d.proporcion;
  }
  function zonaCara(e) {
    const d = DOCUMENTOS[e.tipo];
    return d.girable && !e.vertical ? d.caraHorizontal : d.cara;
  }

  // ------------------------------------------------------------- analisis de imagen

  // Luminancia (0-255) de un ImageData.
  function luminancia(img) {
    const { data, width, height } = img;
    const lum = new Float32Array(width * height);
    const quemado = new Uint8Array(width * height);
    for (let i = 0, p = 0; p < lum.length; i += 4, p++) {
      const r = data[i], g = data[i + 1], b = data[i + 2];
      lum[p] = 0.299 * r + 0.587 * g + 0.114 * b;
      // Reflejo: casi blanco puro y sin color (el plastico refleja la luz tal cual).
      quemado[p] = r > 245 && g > 245 && b > 245 ? 1 : 0;
    }
    return { lum, quemado, width, height };
  }

  function nitidez({ lum, width, height }) {
    let suma = 0, suma2 = 0, n = 0;
    for (let y = 1; y < height - 1; y += 1) {
      for (let x = 1; x < width - 1; x += 1) {
        const i = y * width + x;
        const v = 4 * lum[i] - lum[i - 1] - lum[i + 1] - lum[i - width] - lum[i + width];
        suma += v; suma2 += v * v; n++;
      }
    }
    const media = suma / n;
    return suma2 / n - media * media;
  }

  function fraccion(quemado, width, z) {
    const height = quemado.length / width;
    const x0 = Math.floor(z.x * width), x1 = Math.ceil((z.x + z.w) * width);
    const y0 = Math.floor(z.y * height), y1 = Math.ceil((z.y + z.h) * height);
    let n = 0, t = 0;
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { n += quemado[y * width + x]; t++; }
    return t ? n / t : 0;
  }

  // Lados del marco donde hay un borde claro (el canto de la identificacion). La muestra
  // incluye un margen alrededor del marco (m, fraccion): el borde debe caer cerca de la linea.
  function ladosConBorde({ lum, width, height }, m) {
    const gx = (x, y) => Math.abs(lum[y * width + Math.min(width - 1, x + 1)] - lum[y * width + Math.max(0, x - 1)]);
    const gy = (x, y) => Math.abs(lum[Math.min(height - 1, y + 1) * width + x] - lum[Math.max(0, y - 1) * width + x]);
    const mx = m * width / (1 + 2 * m), my = m * height / (1 + 2 * m);  // la linea del marco
    const banda = (c, tam) => [Math.max(1, Math.floor(c - tam)), Math.ceil(c + tam)];
    const media = (fn, xs, ys) => {
      let s = 0, n = 0;
      for (let y = ys[0]; y < ys[1]; y++) for (let x = xs[0]; x < xs[1]; x++) { s += fn(x, y); n++; }
      return n ? s / n : 0;
    };
    // Referencia: el gradiente tipico dentro del documento.
    const interior = (media(gx, [Math.floor(width * 0.3), Math.floor(width * 0.7)], [Math.floor(height * 0.3), Math.floor(height * 0.7)])
      + media(gy, [Math.floor(width * 0.3), Math.floor(width * 0.7)], [Math.floor(height * 0.3), Math.floor(height * 0.7)])) / 2;
    const ref = Math.max(6, interior);
    // Banda de +-7% alrededor de la linea: nadie alinea la identificacion al pixel.
    const tx = Math.max(3, width * 0.07), ty = Math.max(3, height * 0.07);
    const centroX = [Math.floor(mx + width * 0.1), Math.floor(width - mx - width * 0.1)];
    const centroY = [Math.floor(my + height * 0.1), Math.floor(height - my - height * 0.1)];
    // Por cada linea que cruza la banda, el borde mas fuerte; luego el promedio. Un canto
    // de 1 px se diluye si se promedia toda la banda, pero su maximo destaca.
    const maxPorFila = (fn, xs, ys) => {
      let s = 0, n = 0;
      for (let y = ys[0]; y < ys[1]; y += 2) {
        let m = 0;
        for (let x = xs[0]; x < xs[1]; x++) m = Math.max(m, fn(x, y));
        s += m; n++;
      }
      return n ? s / n : 0;
    };
    const maxPorColumna = (fn, xs, ys) => {
      let s = 0, n = 0;
      for (let x = xs[0]; x < xs[1]; x += 2) {
        let m = 0;
        for (let y = ys[0]; y < ys[1]; y++) m = Math.max(m, fn(x, y));
        s += m; n++;
      }
      return n ? s / n : 0;
    };
    const lados = [
      maxPorColumna(gy, centroX, banda(my, ty)),           // arriba
      maxPorColumna(gy, centroX, banda(height - my, ty)),  // abajo
      maxPorFila(gx, banda(mx, tx), centroY),              // izquierda
      maxPorFila(gx, banda(width - mx, tx), centroY),      // derecha
    ];
    return lados.filter((v) => v > Math.max(24, ref * 2.2)).length;
  }

  // Revision de una imagen ya recortada al documento (o de una foto subida).
  function revisar(img, zona) {
    const l = luminancia(img);
    let suma = 0;
    for (let i = 0; i < l.lum.length; i++) suma += l.lum[i];
    return {
      brillo: suma / l.lum.length,
      nitidez: nitidez(l),
      reflejoCara: zona ? fraccion(l.quemado, l.width, zona) : 0,
      reflejoTotal: fraccion(l.quemado, l.width, { x: 0, y: 0, w: 1, h: 1 }),
      l,
    };
  }

  // Revisa una foto subida (sin guia): solo avisa, no bloquea.
  async function revisarArchivo(file) {
    const url = URL.createObjectURL(file);
    try {
      const im = new Image();
      im.src = url;
      await im.decode();
      const escala = Math.min(1, 640 / Math.max(im.naturalWidth, im.naturalHeight));
      const cv = document.createElement("canvas");
      cv.width = Math.max(1, Math.round(im.naturalWidth * escala));
      cv.height = Math.max(1, Math.round(im.naturalHeight * escala));
      const ctx = cv.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(im, 0, 0, cv.width, cv.height);
      const r = revisar(ctx.getImageData(0, 0, cv.width, cv.height), null);
      const avisos = [];
      if (r.reflejoTotal > 0.02) avisos.push("parece tener un reflejo de luz");
      if (r.brillo < BRILLO_MIN) avisos.push("se ve oscura");
      if (r.nitidez < NITIDEZ_MIN * 0.6) avisos.push("se ve borrosa");
      if (Math.max(im.naturalWidth, im.naturalHeight) < 900) avisos.push("tiene poca resolución");
      return avisos;
    } catch {
      return [];
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  // ------------------------------------------------------------- camara con guia

  function abrirCamara(inputId) {
    const e = estado[inputId];
    const doc = DOCUMENTOS[e.tipo];
    let stream = null, timer = null, cerrado = false, okDesde = 0, inicio = performance.now(), anterior = null, movidas = 0;

    const capa = $c("div", "cid-capa");
    capa.setAttribute("role", "dialog");
    capa.setAttribute("aria-modal", "true");
    capa.setAttribute("aria-label", `Tomar foto de tu ${doc.largo}`);
    capa.innerHTML = `
      <div class="cid-barra">
        <div class="cid-titulo">${ICONOS[e.tipo]}<span>Foto de tu ${doc.largo}</span></div>
        <button type="button" class="cid-icono" data-cerrar aria-label="Cerrar">${ICONOS.cerrar}</button>
      </div>
      <div class="cid-escena">
        <video class="cid-video" autoplay muted playsinline></video>
        <div class="cid-mascara"></div>
        <div class="cid-marco"><span class="cid-esq a"></span><span class="cid-esq b"></span><span class="cid-esq c"></span><span class="cid-esq d"></span><div class="cid-zona-cara"></div></div>
        <div class="cid-estado" aria-live="polite"><span class="cid-punto"></span><span data-estado>Preparando la cámara…</span></div>
        <img class="cid-foto" alt="Foto tomada" hidden />
      </div>
      <div class="cid-pie">
        <p class="cid-consejo" data-consejo>${doc.consejo}</p>
        <div class="cid-acciones" data-tomar-acciones>
          ${doc.girable ? `<button type="button" class="cid-btn cid-btn-sec" data-girar>${ICONOS.girar}<span>${e.vertical ? "Mi licencia es horizontal" : "Mi licencia es vertical"}</span></button>` : ""}
          <button type="button" class="cid-btn cid-btn-pri" data-tomar disabled>${ICONOS.camara}<span>Tomar foto</span></button>
        </div>
        <div class="cid-acciones" data-revisar-acciones hidden>
          <button type="button" class="cid-btn cid-btn-sec" data-repetir>Repetir</button>
          <button type="button" class="cid-btn cid-btn-pri" data-usar>${ICONOS.ok}<span>Usar esta foto</span></button>
        </div>
      </div>`;
    document.body.appendChild(capa);
    document.body.classList.add("cid-abierta");

    const q = (s) => capa.querySelector(s);
    const video = q(".cid-video"), marco = q(".cid-marco"), escena = q(".cid-escena");
    const txt = q("[data-estado]"), btnTomar = q("[data-tomar]"), foto = q(".cid-foto");
    const muestra = document.createElement("canvas");
    const mctx = muestra.getContext("2d", { willReadFrequently: true });
    let capturado = null;

    function colocarMarco() {
      const w = escena.clientWidth, h = escena.clientHeight;
      const p = proporcion(e);
      // El marco ocupa casi todo el ancho, sin pasarse del alto disponible.
      let mw = Math.min(w * 0.88, (h * 0.78) * p);
      let mh = mw / p;
      marco.style.width = `${mw}px`;
      marco.style.height = `${mh}px`;
      marco.style.left = `${(w - mw) / 2}px`;
      marco.style.top = `${(h - mh) / 2}px`;
      const z = zonaCara(e);
      Object.assign(q(".cid-zona-cara").style, { left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%` });
    }

    // Rectangulo del marco en pixeles del video (el video se ve con object-fit: cover).
    function marcoEnVideo(margen) {
      const vw = video.videoWidth, vh = video.videoHeight;
      const cw = escena.clientWidth, ch = escena.clientHeight;
      const s = Math.max(cw / vw, ch / vh);
      const ox = (cw - vw * s) / 2, oy = (ch - vh * s) / 2;
      const r = marco.getBoundingClientRect(), base = escena.getBoundingClientRect();
      const mx = r.width * margen, my = r.height * margen;
      const x = (r.left - base.left - mx - ox) / s, y = (r.top - base.top - my - oy) / s;
      const w = (r.width + 2 * mx) / s, h = (r.height + 2 * my) / s;
      const x0 = Math.max(0, x), y0 = Math.max(0, y);
      return { x: x0, y: y0, w: Math.min(vw - x0, w - (x0 - x)), h: Math.min(vh - y0, h - (y0 - y)) };
    }

    function poner(texto, clase) {
      txt.textContent = texto;
      capa.dataset.calidad = clase;
    }

    function analizar() {
      if (cerrado || capturado || video.readyState < 2 || !video.videoWidth) return;
      const MARGEN = 0.08;
      const r = marcoEnVideo(MARGEN);
      if (r.w < 20 || r.h < 20) return;
      muestra.width = MUESTRA_ANCHO;
      muestra.height = Math.max(20, Math.round(MUESTRA_ANCHO * r.h / r.w));
      mctx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, muestra.width, muestra.height);
      const img = mctx.getImageData(0, 0, muestra.width, muestra.height);
      // Zona de la cara dentro de la muestra (que incluye el margen alrededor del marco).
      const z = zonaCara(e), k = 1 + 2 * MARGEN;
      const zona = { x: (MARGEN + z.x) / k, y: (MARGEN + z.y) / k, w: z.w / k, h: z.h / k };
      const res = revisar(img, zona);
      let movimiento = 0;
      if (anterior && anterior.length === res.l.lum.length) {
        let s = 0;
        for (let i = 0; i < anterior.length; i += 7) s += Math.abs(anterior[i] - res.l.lum[i]);
        movimiento = s / (anterior.length / 7);
      }
      anterior = res.l.lum;
      movidas = movimiento > MOVIMIENTO_MAX ? movidas + 1 : 0;
      const bordes = ladosConBorde(res.l, MARGEN);

      let problema = null;
      if (res.brillo < BRILLO_MIN) problema = "Busca más luz";
      else if (res.reflejoCara > REFLEJO_CARA_MAX) problema = "Hay un reflejo sobre la foto: inclina un poco la identificación";
      else if (res.reflejoTotal > REFLEJO_TOTAL_MAX) problema = "Hay un reflejo de luz: aléjate de la lámpara o la ventana";
      else if (res.brillo > BRILLO_MAX) problema = "Hay demasiada luz";
      else if (bordes < BORDES_MIN) problema = "Acerca la identificación hasta que llene el marco";
      else if (movidas >= MOVIMIENTO_SEGUIDAS) problema = "Sostén la identificación un poco más quieta";
      else if (res.nitidez < NITIDEZ_MIN) problema = "Enfocando… mantén la identificación quieta";

      const ahora = performance.now();
      if (problema) {
        okDesde = 0;
        poner(problema, "mal");
        // Si nunca queda perfecto (camara muy mala, plastico mate), se deja tomar igual.
        btnTomar.disabled = ahora - inicio < RESPALDO_MS;
        if (!btnTomar.disabled) btnTomar.querySelector("span").textContent = "Tomar foto de todas formas";
      } else {
        okDesde = okDesde || ahora;
        const listo = ahora - okDesde >= ESTABLE_MS;
        poner(listo ? "¡Bien! Toma la foto" : "Así, no te muevas…", listo ? "bien" : "casi");
        btnTomar.disabled = !listo;
        btnTomar.querySelector("span").textContent = "Tomar foto";
      }
    }

    function tomar() {
      const r = marcoEnVideo(0.03);
      const cv = document.createElement("canvas");
      // Buena resolucion para comparar la cara: el lado largo hasta 1600 px.
      const escala = Math.min(1, 1600 / Math.max(r.w, r.h));
      cv.width = Math.round(r.w * escala);
      cv.height = Math.round(r.h * escala);
      cv.getContext("2d").drawImage(video, r.x, r.y, r.w, r.h, 0, 0, cv.width, cv.height);
      cv.toBlob((blob) => {
        if (!blob) return;
        capturado = new File([blob], `${e.tipo}-${Date.now()}.jpg`, { type: "image/jpeg" });
        foto.src = URL.createObjectURL(capturado);
        foto.hidden = false;
        capa.classList.add("cid-revisando");
        q("[data-tomar-acciones]").hidden = true;
        q("[data-revisar-acciones]").hidden = false;
        q("[data-consejo]").textContent = "Revisa que se lea bien y que no haya reflejo sobre la foto.";
        poner("Revisa la foto", "bien");
      }, "image/jpeg", 0.92);
    }

    function repetir() {
      if (foto.src) URL.revokeObjectURL(foto.src);
      capturado = null;
      foto.hidden = true;
      capa.classList.remove("cid-revisando");
      q("[data-tomar-acciones]").hidden = false;
      q("[data-revisar-acciones]").hidden = true;
      q("[data-consejo]").textContent = doc.consejo;
      okDesde = 0;
      inicio = performance.now();
      btnTomar.disabled = true;
    }

    function cerrar() {
      cerrado = true;
      clearInterval(timer);
      stream?.getTracks().forEach((t) => t.stop());
      window.removeEventListener("resize", colocarMarco);
      document.removeEventListener("keydown", tecla);
      if (foto.src) URL.revokeObjectURL(foto.src);
      document.body.classList.remove("cid-abierta");
      capa.remove();
    }

    function usar() {
      if (!capturado) return;
      const input = document.getElementById(inputId);
      const dt = new DataTransfer();
      dt.items.add(capturado);
      input.files = dt.files;
      input.dataset.guiada = "1";
      cerrar();
      input.dispatchEvent(new Event("change"));
    }

    const tecla = (ev) => { if (ev.key === "Escape") cerrar(); };
    document.addEventListener("keydown", tecla);
    q("[data-cerrar]").onclick = cerrar;
    btnTomar.onclick = tomar;
    q("[data-repetir]").onclick = repetir;
    q("[data-usar]").onclick = usar;
    const girar = q("[data-girar]");
    if (girar) girar.onclick = () => {
      e.vertical = !e.vertical;
      girar.querySelector("span").textContent = e.vertical ? "Mi licencia es horizontal" : "Mi licencia es vertical";
      sincronizarOrientacion(inputId);
      colocarMarco();
      okDesde = 0;
      anterior = null;
    };
    window.addEventListener("resize", colocarMarco);
    colocarMarco();

    navigator.mediaDevices.getUserMedia({
      audio: false,
      // Camara trasera si hay; resolucion alta para que el texto y la cara salgan nitidos.
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
    }).then((s) => {
      if (cerrado) { s.getTracks().forEach((t) => t.stop()); return; }
      stream = s;
      video.srcObject = s;
      video.onloadedmetadata = () => { colocarMarco(); poner("Coloca tu identificación dentro del marco", "mal"); };
      timer = setInterval(analizar, ANALISIS_MS);
    }).catch(() => {
      poner("No pudimos abrir la cámara. Permite el acceso o sube un archivo.", "mal");
    });
  }

  // ------------------------------------------------------------- selector

  function sincronizarOrientacion(inputId) {
    const e = estado[inputId];
    const raiz = document.querySelector(`[data-cid="${inputId}"]`);
    if (!raiz) return;
    raiz.querySelectorAll("[data-orientacion]").forEach((b) => b.setAttribute("aria-pressed", String((b.dataset.orientacion === "vertical") === e.vertical)));
  }

  function montar({ inputId, contenedor, textoPaso }) {
    estado[inputId] = { tipo: "ine", vertical: true };
    const e = estado[inputId];
    const raiz = $c("div", "cid-selector");
    raiz.dataset.cid = inputId;
    raiz.innerHTML = `
      <p class="cid-pregunta" id="${inputId}-pregunta">¿Qué identificación vas a usar?</p>
      <div class="cid-tipos" role="radiogroup" aria-labelledby="${inputId}-pregunta">
        ${Object.entries(DOCUMENTOS).map(([k, d]) => `
          <button type="button" class="cid-tipo" role="radio" data-tipo="${k}" aria-checked="${k === "ine"}">
            ${ICONOS[k]}<span>${d.nombre}</span>
          </button>`).join("")}
      </div>
      <div class="cid-orientacion" hidden>
        <span>Tu licencia es:</span>
        <button type="button" class="cid-chip" data-orientacion="vertical" aria-pressed="true">Vertical</button>
        <button type="button" class="cid-chip" data-orientacion="horizontal" aria-pressed="false">Horizontal</button>
      </div>
      <button type="button" class="btn btn-primary cid-abrir">${ICONOS.camara}<span>Tomar foto con guía</span></button>
      <p class="cid-nota">La cámara te avisa si hay reflejo o está borrosa. Solo se guarda lo que queda dentro del marco.</p>`;
    contenedor.prepend(raiz);

    const actualizar = () => {
      raiz.querySelectorAll(".cid-tipo").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.tipo === e.tipo)));
      raiz.querySelector(".cid-orientacion").hidden = e.tipo !== "licencia";
      if (textoPaso) textoPaso.textContent = `Toma una foto clara del frente de tu ${DOCUMENTOS[e.tipo].largo}.`;
      sincronizarOrientacion(inputId);
    };
    raiz.querySelectorAll(".cid-tipo").forEach((b) => b.addEventListener("click", () => {
      if (e.tipo === b.dataset.tipo) return;
      e.tipo = b.dataset.tipo;
      actualizar();
      // La foto que ya habia era de otro documento: se quita.
      const input = document.getElementById(inputId);
      if (input.files.length) { input.value = ""; input.dispatchEvent(new Event("change")); }
    }));
    // Flechas para moverse entre opciones (radiogroup accesible).
    raiz.querySelector(".cid-tipos").addEventListener("keydown", (ev) => {
      if (!["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp"].includes(ev.key)) return;
      ev.preventDefault();
      const ks = Object.keys(DOCUMENTOS);
      const i = (ks.indexOf(e.tipo) + (ev.key === "ArrowRight" || ev.key === "ArrowDown" ? 1 : ks.length - 1)) % ks.length;
      raiz.querySelector(`[data-tipo="${ks[i]}"]`).click();
      raiz.querySelector(`[data-tipo="${ks[i]}"]`).focus();
    });
    raiz.querySelectorAll("[data-orientacion]").forEach((b) => b.addEventListener("click", () => {
      e.vertical = b.dataset.orientacion === "vertical";
      sincronizarOrientacion(inputId);
    }));
    raiz.querySelector(".cid-abrir").addEventListener("click", () => abrirCamara(inputId));
    actualizar();
  }

  window.CapturaId = {
    montar,
    tipo: (inputId) => estado[inputId]?.tipo || "ine",
    nombre: (inputId) => DOCUMENTOS[estado[inputId]?.tipo || "ine"].largo,
    revisarArchivo,
  };
})();
