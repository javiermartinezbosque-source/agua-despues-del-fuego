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
  divisor.classList.toggle("oculto", modo !== "comparar" || !(conVeg || conSusc));   // nada que comparar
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


// ---------- 7. Dónde actuar primero (fase 9) ----------
if (typeof PRIORIDAD !== "undefined") {
  mapa.createPane("prioridad").style.zIndex = 415;      // encima de antes/después, debajo de cauces y pueblos
  const COL_PRIO = { "Muy alta": "#d7301f", "Alta": "#fc8d59", "Media": "#fdcc8a", "Baja": "#fef0d9" };
  const CONSEJO = {
    "Muy alta": "Actuar primero: acolchado (mulching) de las laderas marcadas, barreras de troncos o fajinas en las vaguadas y limpieza de los cruces aguas abajo.",
    "Alta": "Actuar a continuación, con las mismas medidas que en las de prioridad muy alta.",
    "Media": "Vigilar: revisar cauces y cruces después de las primeras lluvias.",
    "Baja": "Sin actuación urgente."
  };
  const fmtN = (x, d = 0) => x.toLocaleString("es-ES", { maximumFractionDigits: d, minimumFractionDigits: d });
  const PR = PRIORIDAD.resumen;
  const porId = {};

  const capaSub = L.geoJSON(PRIORIDAD.subcuencas, {
    pane: "prioridad",
    style: f => ({ color: "#333", weight: 1, fillColor: COL_PRIO[f.properties.prioridad],
                   fillOpacity: f.properties.prioridad === "Baja" ? 0.25 : 0.55 }),
    onEachFeature: (f, capa) => {
      const p = f.properties;
      porId[p.id] = capa;
      capa.bindPopup(`
        <div class="popup">
          <h3>${p.puesto}.º — prioridad <span class="clase" style="background:${COL_PRIO[p.prioridad]};color:${p.prioridad === "Baja" || p.prioridad === "Media" ? "#333" : "#fff"}">${p.prioridad.toLowerCase()}</span></h3>
          <p>Subcuenca de ${fmtN(p.area_km2, 1)} km², al ${p.referencia}. Quemada en un <b>${fmtN(p.quemado_pct)} %</b>.</p>
          <p>Con la tormenta de 100 años genera <b>${fmtN(p.dv_m3 / 1000)} mil m³ más</b> de agua que antes del incendio.</p>
          <p>Laderas quemadas en pendiente (severidad moderada-alta o alta, ≥ 15°): <b>${fmtN(p.laderas_km2, 2)} km²</b>.</p>
          <p>Aguas abajo, en zona de susceptibilidad alta (repartido según el agua que aporta):
            <b>${fmtN(p.edificios_eq)}</b> edificios y <b>${fmtN(p.cruces_eq)}</b> cruces de vías con arroyos.</p>
          <div class="consejo">${CONSEJO[p.prioridad]}</div>
        </div>`);
    }
  });
  const capaLaderas = L.imageOverlay("datos/tratamiento.png", PR.laderas_limites, { pane: "prioridad", opacity: 0.9 });
  const capaCruces = L.layerGroup(PRIORIDAD.cruces.map(c => L.marker([c.coords[1], c.coords[0]], {
    pane: "encima",
    icon: L.divIcon({ className: "", html: `<div class="marca-cruce"><span>${c.puesto}</span></div>`, iconSize: [18, 18], iconAnchor: [9, 9] })
  }).bindPopup(`
    <div class="popup">
      <h3>Cruce n.º ${c.puesto}: ${c.tipo === "cruce_pista" ? "pista" : "carretera o calle"} sobre un arroyo</h3>
      <p>Drena ${fmtN(c.cuenca_km2, 1)} km². Con la tormenta de 100 años le llegarían <b>${fmtN(c.m3_extra / 1000)} mil m³ más</b>
        de agua${c.aumento_pct != null ? ` (<b>+${c.aumento_pct} %</b>)` : ""}, además de ceniza, tierra y ramas.</p>
      <div class="consejo">Revisar la obra de paso (alcantarilla o badén) y limpiarla antes de las lluvias: si se tapona,
        el agua corta la pista o la desborda.</div>
    </div>`)));

  const top = PRIORIDAD.subcuencas.features.map(f => f.properties).sort((a, b) => a.puesto - b.puesto);
  const n = c => top.filter(p => p.prioridad === c).length;
  document.getElementById("info-prioridad").innerHTML = `
    ${["Muy alta", "Alta", "Media", "Baja"].map(c => `<div><span class="muestra" style="background:${COL_PRIO[c]};border:1px solid #bbb"></span>${c} (${n(c)} subcuencas)</div>`).join("")}
    <div><span class="muestra" style="background:#8c2d04"></span>Laderas a proteger: ${fmtN(PR.laderas_km2, 1)} km²</div>
    <div><span class="muestra" style="background:#2166ac;transform:rotate(45deg);width:11px;height:11px"></span>Cruces vía-arroyo a revisar (los 10 con más agua extra)</div>
    <ol class="ranking">${top.slice(0, 4).map(p => `
      <li data-id="${p.id}"><span class="puesto" style="background:${COL_PRIO[p.prioridad]};color:${p.prioridad === "Muy alta" ? "#fff" : "#333"}">${p.puesto}</span>
        <span><b>Al ${p.referencia}</b> · ${fmtN(p.quemado_pct)} % quemada<br>
        +${fmtN(p.dv_m3 / 1000)} mil m³ · ${fmtN(p.edificios_eq)} edificios y ${fmtN(p.cruces_eq)} cruces aguas abajo</span></li>`).join("")}
    </ol>
    <p class="nota">Toca una fila para verla en el mapa. Edificios del Catastro y vías de OpenStreetMap. Es orientativo:
      una priorización real necesita visita de campo y los inventarios de la administración.</p>`;
  document.querySelectorAll(".ranking li").forEach(li => li.addEventListener("click", () => {
    const capa = porId[li.dataset.id];
    mapa.fitBounds(capa.getBounds(), { padding: [40, 40] });
    capa.openPopup(capa.getBounds().getCenter());
  }));

  const casilla = document.getElementById("ver-prioridad");
  const info = document.getElementById("info-prioridad");
  const actualizar = () => {
    const si = casilla.checked;
    [capaSub, capaLaderas, capaCruces].forEach(c => si ? c.addTo(mapa) : c.remove());
    info.style.display = si ? "" : "none";
    if (si) {     // para que se lea bien, apaga las capas que se superponen
      ["ver-susceptibilidad", "ver-aumento"].forEach(id => {
        const c = document.getElementById(id);
        if (c.checked) { c.checked = false; c.dispatchEvent(new Event("change")); }
      });
    }
  };
  casilla.addEventListener("change", actualizar);
  actualizar();
}

aplicarModo();
