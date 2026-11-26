// =============================================================
// VISOR — AGUA DESPUÉS DEL FUEGO
// Los datos (límites de las imágenes, cuenca, cauces, pueblos y cifras)
// vienen de datos/capas.js, generado por qgis/06_exportar_visor.py.
// =============================================================

// ---------- 1. Mapa base ----------
const mapa = L.map("mapa", { zoomControl: true });

const osm = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 18,
  attribution: "© OpenStreetMap"
});

// Ortofoto del PNOA (IGN), por WMS
const ortofoto = L.tileLayer.wms("https://www.ign.es/wms-inspire/pnoa-ma", {
  layers: "OI.OrthoimageCoverage",
  format: "image/jpeg",
  maxZoom: 19,
  attribution: "PNOA © IGN (CC-BY 4.0 scne.es)"
});

ortofoto.addTo(mapa);
L.control.layers({ "Ortofoto PNOA": ortofoto, "OpenStreetMap": osm }, null,
  { position: "topright" }).addTo(mapa);
L.control.scale({ imperial: false }).addTo(mapa);


// ---------- 2. Panes: capas "antes" y "después" separadas ----------
// Cada pane es una capa HTML independiente; así podemos recortar una
// a la izquierda y la otra a la derecha del divisor.
mapa.createPane("antes").style.zIndex = 410;
mapa.createPane("despues").style.zIndex = 411;
mapa.createPane("encima").style.zIndex = 420;

const capaAntes = L.imageOverlay("datos/clase_pre.png", LIMITES.clase_pre,
  { pane: "antes", opacity: 0.85 });
const capaDespues = L.imageOverlay("datos/clase_post.png", LIMITES.clase_post,
  { pane: "despues", opacity: 0.85 });
const capaAumento = L.imageOverlay("datos/aumento_escorrentia.png", LIMITES.aumento,
  { pane: "encima", opacity: 1 });
const capaSeveridad = L.imageOverlay("datos/severidad.png", LIMITES.severidad, { opacity: 0.75 });

// Vegetación: Sentinel-2 en falso color infrarrojo (fase 8). Va en los mismos panes
// "antes" y "despues", así el divisor la compara igual que la susceptibilidad.
const vegAntes = L.imageOverlay("datos/vegetacion_pre.jpg", VEGETACION.limites.pre, { pane: "antes" });
const vegDespues = L.imageOverlay("datos/vegetacion_post.jpg", VEGETACION.limites.post, { pane: "despues" });

// Zonas inundables oficiales (SNCZI) a través del servicio WMS de IDEE
const capaSnczi = L.tileLayer.wms("https://servicios.idee.es/wms-inspire/riesgos-naturales/inundaciones", {
  layers: "NZ.Flood.FluvialT100",
  format: "image/png",
  transparent: true,
  opacity: 0.7,
  pane: "encima",
  attribution: "SNCZI © MITECO"
});

const capaCauces = L.geoJSON(CAUCES, {
  pane: "encima",
  style: { color: "#e6f2ff", weight: 1, opacity: 0.7 },   // claro, para no confundirse con el SNCZI (azul)
  interactive: false
});

const capaCuenca = L.geoJSON(CUENCA, {
  pane: "encima",
  style: { color: "#111", weight: 2.5, fill: false, dashArray: "6 4" },
  interactive: false
}).addTo(mapa);

// Encuadre inicial. Se repite al terminar de cargar la página por si el
// contenedor del mapa todavía no tenía tamaño cuando se ejecutó el script.
function encuadrar() {
  mapa.invalidateSize();
  mapa.fitBounds(capaCuenca.getBounds(), { padding: [20, 20], maxZoom: 14 });
}
encuadrar();
window.addEventListener("load", encuadrar);


// ---------- 3. Pueblos con su ficha ----------
const COLORES_CLASE = { "Muy baja": "#1a9850", "Baja": "#a6d96a", "Media": "#e0b400",
                        "Alta": "#f46d43", "Muy alta": "#a50026" };

function etiquetaClase(texto) {
  if (!texto) return "fuera de la cuenca piloto";
  return `<span class="clase" style="background:${COLORES_CLASE[texto]}">${texto}</span>`;
}

L.geoJSON(PUEBLOS, {
  pane: "encima",
  pointToLayer: (f, latlng) => L.circleMarker(latlng, {
    radius: 7, color: "#111", weight: 2, fillColor: "#fff", fillOpacity: 1
  }),
  onEachFeature: (f, capa) => {
    const p = f.properties;
    capa.bindTooltip(p.nombre, { permanent: true, direction: "right", offset: [8, 0] });
    capa.bindPopup(`
      <div class="popup">
        <h3>${p.nombre}</h3>
        <p>Altura sobre el cauce más cercano (HAND): <strong>${p.hand} m</strong></p>
        <p>Distancia al cauce: <strong>${p.distancia} m</strong></p>
        <p>Susceptibilidad antes: ${etiquetaClase(p.clase_pre)}</p>
        <p>Susceptibilidad después: ${etiquetaClase(p.clase_post)}</p>
      </div>`);
  }
}).addTo(mapa);


// ---------- 4. Cifras del panel ----------
const R = RESUMEN;
document.getElementById("cifras").innerHTML = `
  <div class="cifra"><b>${String(R.superficie_km2).replace(".", ",")} km²</b><span>cuenca piloto</span></div>
  <div class="cifra fuego"><b>${R.quemado_pct} %</b><span>quemada (${R.sev_alta_pct} % con severidad alta)</span></div>
  <div class="cifra"><b>${String(R.p0_quemado_pre).replace(".", ",")} → ${String(R.p0_quemado_post).replace(".", ",")} mm</b><span>lluvia que absorbe el suelo antes de escurrir (zona quemada)</span></div>
  <div class="cifra fuego"><b>+${R.aumento_garganta_17} %</b><span>escorrentía en la garganta quemada principal</span></div>
  <div class="cifra fuego"><b>+${R.aumento_navaluenga} %</b><span>escorrentía del Alberche al llegar a Navaluenga</span></div>
  <div class="cifra"><b>${Math.round(R.pd_t100)} mm/día</b><span>lluvia de 100 años (5.2-IC), tc = ${R.tc_h.toFixed(1).replace(".", ",")} h</span></div>
  <div class="cifra fuego"><b>${Math.round(R.q100_pre)} → ${Math.round(R.q100_post)} m³/s</b><span>caudal de 100 años en Navaluenga (método racional)</span></div>`;
if (typeof VALIDACION !== "undefined") {
  const V = VALIDACION, n = (x, d = 2) => x.toFixed(d).replace(".", ",");
  document.getElementById("validacion").innerHTML = `
    <div class="cifras">
      <div class="cifra"><b>${n(V.auc_cuenca_post)}</b><span>AUC frente a la zona inundable T100 oficial (SNCZI)</span></div>
      <div class="cifra"><b>${Math.round(V.snczi_en_media_o_mas_pct)} %</b><span>de la zona oficial cae en clase media o superior</span></div>
      <div class="cifra"><b>${n(V.montecarlo.cambia_clase_pct_media, 1)} %</b><span>de celdas cambian de clase al variar los pesos AHP ±20 %</span></div>
      <div class="cifra"><b>${Math.round(V.alta_estable_pct)} %</b><span>de las celdas alta/muy alta lo siguen siendo en ≥ 90 % de los casos</span></div>
    </div>
    <p class="nota">AUC = 1 sería un acierto perfecto y 0,5, el azar. En toda la cuenca da ${n(V.auc_cuenca_post)}; solo
      en un corredor de 1 km alrededor del Alberche (más exigente), ${n(V.auc_corredor_post)}. La sensibilidad usa
      ${V.montecarlo.n} combinaciones de pesos al azar (Monte Carlo): el AUC del corredor se mueve entre
      ${n(V.montecarlo.auc_corredor_min)} y ${n(V.montecarlo.auc_corredor_max)}.</p>`;
}

document.getElementById("leyenda-clases").innerHTML = Object.entries(COLORES_CLASE)
  .map(([nombre, color]) => nombre === "Muy baja"
    ? `<div><span class="muestra" style="border:1px solid #999"></span>${nombre} (sin color)</div>`
    : `<div><span class="muestra" style="background:${color}"></span>${nombre}</div>`)
  .join("");


// ---------- 5. Comparador antes / después ----------
const divisor = document.getElementById("divisor");
let posicion = 0.5;          // posición del divisor (0 = borde izquierdo, 1 = derecho)
let modo = "comparar";

// Recorta los panes según la posición del divisor. Los panes se mueven al
// arrastrar el mapa, así que se calcula en coordenadas de "capa" de Leaflet.
function recortar() {
  const paneAntes = mapa.getPane("antes");
  const paneDespues = mapa.getPane("despues");
  if (modo !== "comparar") {
    paneAntes.style.clip = paneDespues.style.clip = "";
    return;
  }
  const tam = mapa.getSize();
  const nw = mapa.containerPointToLayerPoint([0, 0]);
  const se = mapa.containerPointToLayerPoint(tam);
  const x = mapa.containerPointToLayerPoint([tam.x * posicion, 0]).x;
  paneAntes.style.clip = `rect(${nw.y}px, ${x}px, ${se.y}px, ${nw.x}px)`;
  paneDespues.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${x}px)`;
  divisor.style.left = `${posicion * 100}%`;
}

// Arrastrar el divisor (ratón y pantalla táctil)
function moverDivisor(e) {
  const caja = mapa.getContainer().getBoundingClientRect();
  const xCliente = e.touches ? e.touches[0].clientX : e.clientX;
  posicion = Math.min(Math.max((xCliente - caja.left) / caja.width, 0.02), 0.98);
  recortar();
}
function soltar() {
  document.removeEventListener("mousemove", moverDivisor);
  document.removeEventListener("touchmove", moverDivisor);
  mapa.dragging.enable();
}
function agarrar(e) {
  e.preventDefault();
  mapa.dragging.disable();      // que el mapa no se mueva mientras arrastramos
  document.addEventListener("mousemove", moverDivisor);
  document.addEventListener("touchmove", moverDivisor, { passive: false });
  document.addEventListener("mouseup", soltar, { once: true });
  document.addEventListener("touchend", soltar, { once: true });
}
divisor.addEventListener("mousedown", agarrar);
divisor.addEventListener("touchstart", agarrar, { passive: false });
mapa.on("move zoom resize", recortar);

// Muestra u oculta cada capa según el modo (antes / después / comparar) y sus casillas
function aplicarModo() {
  modo = document.querySelector('input[name="modo"]:checked').value;
  const verAntes = modo === "pre" || modo === "comparar";
  const verDespues = modo === "post" || modo === "comparar";
  const conVeg = document.getElementById("ver-vegetacion").checked;
  const conSusc = document.getElementById("ver-susceptibilidad").checked;
  const poner = (capa, si) => si ? capa.addTo(mapa) : capa.remove();
  // Primero la vegetación (queda debajo) y después la susceptibilidad (encima)
  poner(vegAntes, verAntes && conVeg);
  poner(vegDespues, verDespues && conVeg);
  capaAntes.remove(); capaDespues.remove();
  poner(capaAntes, verAntes && conSusc);
  poner(capaDespues, verDespues && conSusc);
  divisor.classList.toggle("oculto", modo !== "comparar");
  recortar();
}
document.querySelectorAll('input[name="modo"], #ver-vegetacion, #ver-susceptibilidad')
  .forEach(r => r.addEventListener("change", aplicarModo));

// Explicación del falso color (aparece al activar la capa)
const fechaES = f => new Date(f + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "long" });
const infoVeg = document.getElementById("info-vegetacion");
infoVeg.innerHTML = `
  <div><span class="muestra" style="background:#c8323c"></span>Rojo: vegetación viva</div>
  <div><span class="muestra" style="background:#3d4f4a"></span>Gris oscuro verdoso: quemado (ceniza y carbón)</div>
  <div><span class="muestra" style="background:#b9c3c9"></span>Gris claro: pasto seco, suelo desnudo, rocas, pueblos</div>
  <div><span class="muestra" style="background:#111"></span>Negro: agua (embalse)</div>
  <p class="nota">Imágenes Sentinel-2 del ${fechaES(VEGETACION.fecha_pre)} (antes) y del ${fechaES(VEGETACION.fecha_post)}
    (después) en <b>falso color infrarrojo</b>: las plantas sanas reflejan mucho infrarrojo y por eso se ven rojas.
    El <b>${VEGETACION.perdida_pct} %</b> de la cuenca (${String(VEGETACION.perdida_km2).replace(".", ",")} km²) perdió
    vegetación de forma clara.</p>`;
const actualizarInfoVeg = () => infoVeg.style.display = document.getElementById("ver-vegetacion").checked ? "" : "none";
document.getElementById("ver-vegetacion").addEventListener("change", actualizarInfoVeg);
actualizarInfoVeg();


// ---------- 6. Casillas de otras capas ----------
function enlazar(idCasilla, capa) {
  const casilla = document.getElementById(idCasilla);
  const actualizar = () => casilla.checked ? capa.addTo(mapa) : capa.remove();
  casilla.addEventListener("change", actualizar);
  actualizar();
}
enlazar("ver-aumento", capaAumento);
enlazar("ver-severidad", capaSeveridad);
enlazar("ver-snczi", capaSnczi);
enlazar("ver-cauces", capaCauces);

aplicarModo();
