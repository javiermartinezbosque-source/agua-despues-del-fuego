// =============================================================
// ANIMACIÓN — CÓMO BAJA EL AGUA (sin y con incendio)
// Datos: datos/animacion.js (ANIMACION) y datos/red_flujo.bin, generados por
// qgis/07_animacion_escorrentia.py.
//
// Idea: cada "partícula" es un paquete de agua (25 m³) que nace donde llueve
// y el suelo no la absorbe, y baja de celda en celda (10 m) por la dirección
// de máxima pendiente, tardando en cada celda el tiempo calculado en QGIS.
// =============================================================
const A = ANIMACION;
const GR = A.grilla;
const DUR = A.duracion_min;
const FIN = A.total_min;
const fmt = (n, dec = 0) => n.toLocaleString("es-ES", { maximumFractionDigits: dec, minimumFractionDigits: dec });


// ---------- 1. Mapa base ----------
const mapa = L.map("mapa", { zoomControl: true });
const osm = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 18, attribution: "© OpenStreetMap"
});
const ortofoto = L.tileLayer.wms("https://www.ign.es/wms-inspire/pnoa-ma", {
  layers: "OI.OrthoimageCoverage", format: "image/jpeg", maxZoom: 19,
  attribution: "PNOA © IGN (CC-BY 4.0 scne.es)"
}).addTo(mapa);
L.control.layers({ "Ortofoto PNOA": ortofoto, "OpenStreetMap": osm }, null, { position: "topright" }).addTo(mapa);
L.control.scale({ imperial: false }).addTo(mapa);

mapa.createPane("antes").style.zIndex = 410;
mapa.createPane("despues").style.zIndex = 411;
mapa.createPane("encima").style.zIndex = 420;

const capaCuenca = L.geoJSON(CUENCA, {
  pane: "encima", interactive: false,
  style: { color: "#33424d", weight: 1.5, opacity: .7, fill: false, dashArray: "5 5" }
}).addTo(mapa);

L.geoJSON(PUEBLOS, {
  pane: "encima",
  pointToLayer: (f, latlng) => L.circleMarker(latlng, {
    radius: 5, color: "#111", weight: 2, fillColor: "#fff", fillOpacity: 1
  }),
  onEachFeature: (f, capa) =>
    capa.bindTooltip(f.properties.nombre, { permanent: true, direction: "right", offset: [8, 0] })
}).addTo(mapa);

function encuadrar() {
  mapa.invalidateSize();
  // Abajo se deja sitio para el recuadro del relato
  const abajo = Math.min(document.getElementById("relato").offsetHeight + 40, mapa.getSize().y * 0.45);
  mapa.fitBounds(capaCuenca.getBounds(), { paddingTopLeft: [20, 40], paddingBottomRight: [20, abajo], maxZoom: 14, animate: false });
}
encuadrar();
window.addEventListener("load", encuadrar);
// Si cambia el tamaño del mapa (ventana, móvil girado…), se vuelve a encuadrar,
// salvo que el usuario ya haya movido o acercado el mapa por su cuenta
let usuarioMovio = false;
["mousedown", "wheel", "touchstart"].forEach(ev =>
  mapa.getContainer().addEventListener(ev, () => { usuarioMovio = true; }, { passive: true }));
new ResizeObserver(() => usuarioMovio ? mapa.invalidateSize() : encuadrar()).observe(mapa.getContainer());


// ---------- 2. Simulación de partículas ----------
let red = null;            // red de flujo: celda siguiente, fila y columna de cada celda

// Generador de números aleatorios con semilla: así, al volver atrás en el
// tiempo, las partículas salen exactamente en los mismos sitios.
function aleatorio(semilla) {
  return () => {
    semilla |= 0; semilla = semilla + 0x6D2B79F5 | 0;
    let t = Math.imul(semilla ^ semilla >>> 15, 1 | semilla);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}

class Escenario {
  constructor(nombre, dtMilesimas, coefC) {
    const n = dtMilesimas.length;
    this.nombre = nombre;
    this.dt = new Float32Array(n);                      // minutos para cruzar cada celda
    for (let i = 0; i < n; i++) this.dt[i] = dtMilesimas[i] / 1000;
    // Probabilidad de que nazca una partícula en cada celda ∝ coeficiente C
    this.acum = new Float64Array(n);
    let s = 0;
    for (let i = 0; i < n; i++) { s += coefC[i]; this.acum[i] = s; }
    this.suma = s;
    this.total = A[nombre].particulas;
    this.celda = new Int32Array(this.total);
    this.resto = new Float32Array(this.total);          // minutos que le quedan en su celda
    // Pequeño desplazamiento fijo de cada partícula (entre -1 y 1): así un arroyo con
    // mucha agua se ve más ancho y brillante que uno con poca
    const az = aleatorio(7);
    this.dx = Float32Array.from({ length: this.total }, () => az() * 2 - 1);
    this.dy = Float32Array.from({ length: this.total }, () => az() * 2 - 1);
    this.reiniciar();
  }
  reiniciar() {
    this.vivas = 0; this.emitidas = 0;
    this.azar = aleatorio(this.nombre === "pre" ? 11 : 29);
  }
  elegirCelda() {                                       // búsqueda binaria en la suma acumulada
    const r = this.azar() * this.suma;
    let lo = 0, hi = this.acum.length - 1;
    while (lo < hi) { const m = (lo + hi) >> 1; if (this.acum[m] > r) hi = m; else lo = m + 1; }
    return lo;
  }
  avanzar(t0, t1) {
    const sig = red.siguiente, paso = t1 - t0;
    // 1) mover las partículas que ya existen
    let j = 0;
    for (let i = 0; i < this.vivas; i++) {
      let c = this.celda[i], r = this.resto[i] - paso;
      while (r <= 0) { c = sig[c]; if (c < 0) break; r += this.dt[c]; }
      if (c < 0) continue;                              // llegó a Navaluenga (sale de la cuenca)
      this.celda[j] = c; this.resto[j] = r;
      this.dx[j] = this.dx[i]; this.dy[j] = this.dy[i]; j++;
    }
    this.vivas = j;
    // 2) mientras llueve, nacen partículas nuevas a ritmo constante
    const objetivo = Math.floor(this.total * Math.min(t1, DUR) / DUR);
    while (this.emitidas < objetivo) {
      const c = this.elegirCelda();
      this.celda[this.vivas] = c;
      this.resto[this.vivas] = this.dt[c] * this.azar();
      this.vivas++; this.emitidas++;
    }
  }
}


// ---------- 3. Capa de dibujo (un lienzo por escenario) ----------
const CapaAgua = L.Layer.extend({
  initialize(opciones) { L.setOptions(this, opciones); },
  onAdd(m) {
    this._lienzo = L.DomUtil.create("canvas", "lienzo-agua", m.getPane(this.options.pane));
    this._ctx = this._lienzo.getContext("2d");
    m.on("move zoomend resize viewreset", this._ajustar, this);
    this._ajustar();
  },
  onRemove(m) {
    this._lienzo.remove();
    m.off("move zoomend resize viewreset", this._ajustar, this);
  },
  // El lienzo cubre la pantalla; al mover el mapa se recoloca y se borran las estelas
  _ajustar() {
    const tam = this._map.getSize();
    if (this._lienzo.width !== tam.x || this._lienzo.height !== tam.y) {
      this._lienzo.width = tam.x; this._lienzo.height = tam.y;
    }
    L.DomUtil.setPosition(this._lienzo, this._map.containerPointToLayerPoint([0, 0]));
    this._ctx.clearRect(0, 0, tam.x, tam.y);
  },
  limpiar() { if (this._ctx) this._ctx.clearRect(0, 0, this._lienzo.width, this._lienzo.height); },
  dibujar(esc, T) {
    if (!this._map) return;
    const ctx = this._ctx, w = this._lienzo.width, h = this._lienzo.height;
    // Estela: en vez de borrar, se desvanece un poco lo dibujado antes
    ctx.globalCompositeOperation = "destination-out";
    ctx.fillStyle = "rgba(0,0,0,0.16)";
    ctx.fillRect(0, 0, w, h);
    // Pintura semitransparente: un punto suelto se ve azul claro y, donde se
    // juntan muchos (arroyos con mucha agua), las capas se superponen hasta un azul marino
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = "rgba(10,60,160,0.35)";
    const s = T.tam, m = s / 2, d = T.tam * 1.3, sig = red.siguiente, F = red.fila, C = red.col;
    for (let i = 0; i < esc.vivas; i++) {
      const c = esc.celda[i];
      let f = F[c], co = C[c];
      const n = sig[c];
      if (n >= 0) {                                     // posición intermedia entre esta celda y la siguiente
        const avance = 1 - esc.resto[i] / esc.dt[c];
        f += (F[n] - f) * avance; co += (C[n] - co) * avance;
      }
      const x = T.x0 + co * T.cx + f * T.fx + esc.dx[i] * d;
      const y = T.y0 + co * T.cy + f * T.fy + esc.dy[i] * d;
      if (x < -4 || y < -4 || x > w + 4 || y > h + 4) continue;
      ctx.fillRect(x - m, y - m, s, s);
    }
  }
});
const aguaAntes = new CapaAgua({ pane: "antes" });
const aguaDespues = new CapaAgua({ pane: "despues" });

// La grilla de 10 m (EPSG:25830) se coloca en la pantalla con una transformación
// afín calculada a partir de tres esquinas: rápida y precisa a esta escala.
function transformacion() {
  const p0 = mapa.latLngToContainerPoint(GR.origen);
  const pc = mapa.latLngToContainerPoint(GR.fin_col);
  const pf = mapa.latLngToContainerPoint(GR.fin_fila);
  return {
    x0: p0.x, y0: p0.y,
    cx: (pc.x - p0.x) / (GR.cols - 1), cy: (pc.y - p0.y) / (GR.cols - 1),
    fx: (pf.x - p0.x) / (GR.filas - 1), fy: (pf.y - p0.y) / (GR.filas - 1),
    tam: Math.max(1.6, Math.min(4, mapa.getZoom() - 11.4))
  };
}


// ---------- 4. Comparador sin / con incendio ----------
const divisor = document.getElementById("divisor");
let posicion = 0.5, modo = "comparar";

function recortar() {
  const pa = mapa.getPane("antes"), pd = mapa.getPane("despues");
  if (modo !== "comparar") { pa.style.clip = pd.style.clip = ""; return; }
  const tam = mapa.getSize();
  const nw = mapa.containerPointToLayerPoint([0, 0]);
  const se = mapa.containerPointToLayerPoint(tam);
  const x = mapa.containerPointToLayerPoint([tam.x * posicion, 0]).x;
  pa.style.clip = `rect(${nw.y}px, ${x}px, ${se.y}px, ${nw.x}px)`;
  pd.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${x}px)`;
  divisor.style.left = `${posicion * 100}%`;
}
function moverDivisor(e) {
  const caja = mapa.getContainer().getBoundingClientRect();
  const xc = e.touches ? e.touches[0].clientX : e.clientX;
  posicion = Math.min(Math.max((xc - caja.left) / caja.width, 0.02), 0.98);
  recortar();
}
function soltar() {
  document.removeEventListener("mousemove", moverDivisor);
  document.removeEventListener("touchmove", moverDivisor);
  mapa.dragging.enable();
}
function agarrar(e) {
  e.preventDefault();
  mapa.dragging.disable();
  document.addEventListener("mousemove", moverDivisor);
  document.addEventListener("touchmove", moverDivisor, { passive: false });
  document.addEventListener("mouseup", soltar, { once: true });
  document.addEventListener("touchend", soltar, { once: true });
}
divisor.addEventListener("mousedown", agarrar);
divisor.addEventListener("touchstart", agarrar, { passive: false });
mapa.on("move zoom resize", recortar);

// Vegetación de fondo (Sentinel-2, falso color; fase 8), en los mismos panes que el agua
const vegAntes = L.imageOverlay("datos/vegetacion_pre.jpg", VEGETACION.limites.pre, { pane: "antes" });
const vegDespues = L.imageOverlay("datos/vegetacion_post.jpg", VEGETACION.limites.post, { pane: "despues" });

function aplicarModo() {
  modo = document.querySelector('input[name="modo"]:checked').value;
  const verAntes = modo === "pre" || modo === "comparar";
  const verDespues = modo === "post" || modo === "comparar";
  const conVeg = document.getElementById("ver-vegetacion").checked;
  verAntes ? aguaAntes.addTo(mapa) : aguaAntes.remove();
  verDespues ? aguaDespues.addTo(mapa) : aguaDespues.remove();
  // bringToBack: la imagen queda debajo del lienzo de las partículas
  verAntes && conVeg ? vegAntes.addTo(mapa).bringToBack() : vegAntes.remove();
  verDespues && conVeg ? vegDespues.addTo(mapa).bringToBack() : vegDespues.remove();
  document.getElementById("nota-vegetacion").style.display = conVeg ? "" : "none";
  divisor.classList.toggle("oculto", modo !== "comparar");
  recortar();
}
document.querySelectorAll('input[name="modo"], #ver-vegetacion').forEach(r => r.addEventListener("change", aplicarModo));
aplicarModo();


// ---------- 5. Hidrograma (SVG) ----------
const svg = document.getElementById("hidrograma");
const NS = "http://www.w3.org/2000/svg";
const G = { izq: 34, der: 292, arr: 14, aba: 146 };
const qMax = Math.ceil(Math.max(A.pre.pico_m3s, A.post.pico_m3s) / 20) * 20;
const px = min => G.izq + (min / FIN) * (G.der - G.izq);
const py = q => G.aba - (q / qMax) * (G.aba - G.arr);

function el(tipo, attrs, texto) {
  const e = document.createElementNS(NS, tipo);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (texto !== undefined) e.textContent = texto;
  svg.appendChild(e);
  return e;
}
el("rect", { class: "lluvia-zona", x: px(0), y: G.arr, width: px(DUR) - px(0), height: G.aba - G.arr });
el("text", { x: px(DUR / 2), y: G.arr + 10, "text-anchor": "middle" }, "lluvia");
for (let q = 0; q <= qMax; q += qMax / 4) {
  el("line", { class: "rejilla", x1: G.izq, x2: G.der, y1: py(q), y2: py(q) });
  el("text", { x: G.izq - 4, y: py(q) + 3, "text-anchor": "end" }, Math.round(q));
}
for (let m = 0; m <= FIN; m += 60) el("text", { x: px(m), y: G.aba + 12, "text-anchor": "middle" }, `${m / 60} h`);
el("line", { class: "eje", x1: G.izq, x2: G.der, y1: G.aba, y2: G.aba });
el("text", { x: 4, y: 10 }, "m³/s");
const camino = h => h.map((q, m) => `${m ? "L" : "M"}${px(m).toFixed(1)},${py(q).toFixed(1)}`).join("");
el("path", { class: "pre", d: camino(A.pre.hidrograma) });
el("path", { class: "post", d: camino(A.post.hidrograma) });
el("line", { class: "pre", x1: 50, x2: 66, y1: 166, y2: 166 });
el("text", { x: 70, y: 169 }, "sin incendio");
el("line", { class: "post", x1: 150, x2: 166, y1: 166, y2: 166 });
el("text", { x: 170, y: 169 }, "con incendio");
const cursor = el("line", { class: "cursor", y1: G.arr, y2: G.aba });
const puntoPre = el("circle", { class: "punto-pre", r: 3.5 });
const puntoPost = el("circle", { class: "punto-post", r: 3.5 });

// Valores interpolados para cualquier instante (no solo minutos enteros)
const interp = (serie, t) => {
  const i = Math.min(Math.floor(t), serie.length - 1), f = t - i;
  return i + 1 < serie.length ? serie[i] * (1 - f) + serie[i + 1] * f : serie[i];
};
const acumulado = h => { let s = 0; return h.map(q => (s += q * 60)); };   // m³ llegados
const volPre = acumulado(A.pre.hidrograma), volPost = acumulado(A.post.hidrograma);
const volMax = volPost[volPost.length - 1];

const ratioPico = A.post.pico_m3s / A.pre.pico_m3s;
const ratioPart = A.post.particulas / A.pre.particulas;
const masAgua = A.post.volumen_escorrentia_m3 - A.pre.volumen_escorrentia_m3;
const hora = min => `${Math.floor(min / 60)} h ${String(Math.round(min % 60)).padStart(2, "0")} min`;

document.getElementById("cifras-anim").innerHTML = `
  <div class="cifra verde"><b>${fmt(A.pre.pico_m3s, 1)} m³/s</b><span>caudal máximo sin incendio</span></div>
  <div class="cifra fuego"><b>${fmt(A.post.pico_m3s, 1)} m³/s</b><span>con incendio (+${fmt((ratioPico - 1) * 100, 0)} %)</span></div>
  <div class="cifra verde"><b>${fmt(A.pre.volumen_escorrentia_m3 / 1e6, 2)} hm³</b><span>agua que escurre sin incendio</span></div>
  <div class="cifra fuego"><b>${fmt(A.post.volumen_escorrentia_m3 / 1e6, 2)} hm³</b><span>con incendio (+${fmt(masAgua / 2500)} piscinas olímpicas)</span></div>
  <p class="contraste">Contraste con el método racional de la norma 5.2-IC (Q = I·C·A·Kt/3,6):
    <b>${fmt(A.q_racional.pre, 0)} → ${fmt(A.q_racional.post, 0)} m³/s</b>. La simulación da picos algo menores porque
    sigue el agua celda a celda y la crecida se reparte en el tiempo.</p>`;
document.getElementById("t-mm").textContent = fmt(A.tormenta_mm, 0);
document.getElementById("t-dur").textContent = hora(DUR);
document.getElementById("t-int").textContent = fmt(A.intensidad_mmh, 1);
document.getElementById("m3-part").textContent = A.m3_por_particula;


// ---------- 6. Relato guiado ----------
const relato = document.getElementById("relato-texto");
function fase(t) {
  const pico = A.post.minuto_pico;
  if (t < 4) return [0, `Empieza la tormenta de <b>100 años</b> de periodo de retorno: <b>${fmt(A.tormenta_mm, 0)} mm en
    ${hora(DUR)}</b> (${fmt(A.intensidad_mmh, 1)} mm/h), igual a los dos lados.`];
  if (t < pico - 25) return [1, `Llueve. Sin incendio, el suelo y la vegetación retienen unas dos terceras partes de la
    lluvia. <b>En lo quemado retienen mucho menos</b>: por eso a la derecha aparecen
    <b class="rojo">${fmt(ratioPart, 1)} veces más puntos</b> de agua.`];
  if (t < pico + 35) return [2, `<b>Máximo caudal en Navaluenga</b>, justo cuando termina la lluvia y toda la cuenca aporta
    a la vez: <b>${fmt(A.pre.pico_m3s, 0)} m³/s</b> sin incendio y <b class="rojo">${fmt(A.post.pico_m3s, 0)} m³/s</b>
    con incendio (<b class="rojo">+${fmt((ratioPico - 1) * 100, 0)} %</b>).`];
  if (t < pico + 120) return [3, `Ya no llueve, pero el agua sigue bajando: las laderas se vacían en los arroyos y el
    Alberche la lleva hacia <b>Navaluenga</b>.`];
  return [4, `El caudal baja poco a poco. Con el incendio, a Navaluenga llegan <b class="rojo">${fmt(masAgua / 1000)} mil m³
    más</b> de agua por la misma tormenta: unas <b>${fmt(masAgua / 2500)} piscinas olímpicas</b>.`];
}
let faseActual = -1;


// ---------- 7. Reloj, reproductor y bucle de dibujo ----------
const deslizador = document.getElementById("tiempo");
const botonPlay = document.getElementById("play");
const textoMinuto = document.getElementById("minuto");
const avisoLluvia = document.getElementById("lluvia");
const $ = id => document.getElementById(id);
deslizador.max = FIN;

let pre = null, post = null;
let t = 0, reproduciendo = true, ultimo = null, irAMinuto = null;
const velocidad = () => Number(document.querySelector('input[name="vel"]:checked').value);  // min simulados por segundo

function avanzarHasta(nuevo) {
  while (t < nuevo) {
    const t1 = Math.min(t + 0.5, nuevo);
    pre.avanzar(t, t1); post.avanzar(t, t1);
    t = t1;
  }
}
function saltarA(nuevo) {
  if (nuevo < t) { pre.reiniciar(); post.reiniciar(); t = 0; }
  avanzarHasta(nuevo);
  aguaAntes.limpiar(); aguaDespues.limpiar();
}
function ponerPlay(si) {
  reproduciendo = si;
  botonPlay.textContent = si ? "⏸" : "▶";
}

function actualizarPanel() {
  textoMinuto.textContent = t < 60 ? `${Math.floor(t)} min` : hora(Math.floor(t));
  deslizador.value = Math.floor(t);
  const llueve = t < DUR;
  avisoLluvia.textContent = llueve ? "🌧️ Lloviendo" : "⛅ Ya no llueve";
  avisoLluvia.classList.toggle("parada", !llueve);

  const qPre = interp(A.pre.hidrograma, t), qPost = interp(A.post.hidrograma, t);
  cursor.setAttribute("x1", px(t)); cursor.setAttribute("x2", px(t));
  puntoPre.setAttribute("cx", px(t)); puntoPre.setAttribute("cy", py(qPre));
  puntoPost.setAttribute("cx", px(t)); puntoPost.setAttribute("cy", py(qPost));

  const vPre = interp(volPre, t), vPost = interp(volPost, t);
  $("q-pre").textContent = fmt(qPre, 1);
  $("q-post").textContent = fmt(qPost, 1);
  $("v-pre").textContent = `${fmt(vPre)} m³ llegados`;
  $("v-post").textContent = `${fmt(vPost)} m³ llegados`;
  $("barra-pre").style.width = `${vPre / volMax * 100}%`;
  $("barra-post").style.width = `${vPost / volMax * 100}%`;

  const [n, texto] = fase(t);
  if (n !== faseActual) { faseActual = n; relato.innerHTML = texto; }
}

function bucle(ahora) {
  if (pre) {
    if (irAMinuto !== null) { saltarA(irAMinuto); irAMinuto = null; }
    else if (reproduciendo && ultimo !== null) {
      const dtReal = Math.min((ahora - ultimo) / 1000, 0.1);     // segundos reales desde el último dibujo
      avanzarHasta(Math.min(t + dtReal * velocidad(), FIN));
      if (t >= FIN) ponerPlay(false);
    }
    actualizarPanel();
    const T = transformacion();
    aguaAntes.dibujar(pre, T);
    aguaDespues.dibujar(post, T);
  }
  ultimo = ahora;
  requestAnimationFrame(bucle);
}

botonPlay.addEventListener("click", () => {
  if (!reproduciendo && t >= FIN) irAMinuto = 0;               // al final, vuelve a empezar
  ponerPlay(!reproduciendo);
});
$("reiniciar").addEventListener("click", () => { irAMinuto = 0; ponerPlay(true); });
deslizador.addEventListener("input", () => { ponerPlay(false); irAMinuto = Number(deslizador.value); });
document.addEventListener("keydown", e => {
  if (e.code === "Space" && !(e.target.tagName === "INPUT" && e.target.type !== "range")) {
    e.preventDefault(); botonPlay.click();
  }
});


// ---------- 8. Carga de la red de flujo ----------
fetch("datos/red_flujo.bin")
  .then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
  .then(buf => {
    const n = A.n_celdas;
    red = {
      siguiente: new Int32Array(buf, 0, n),
      fila: new Uint16Array(buf, 4 * n, n),
      col: new Uint16Array(buf, 6 * n, n)
    };
    pre = new Escenario("pre", new Uint16Array(buf, 8 * n, n), new Uint8Array(buf, 12 * n, n));
    post = new Escenario("post", new Uint16Array(buf, 10 * n, n), new Uint8Array(buf, 13 * n, n));
    $("cargando").classList.add("oculto");
    encuadrar();
    requestAnimationFrame(bucle);
  })
  .catch(err => {
    $("cargando").textContent = "No se pudo cargar la red de drenaje (abre la página con un servidor local).";
    console.error(err);
  });
