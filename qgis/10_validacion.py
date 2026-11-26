# -*- coding: utf-8 -*-
"""
FASE 10 — VALIDACIÓN DEL ÍNDICE Y ANÁLISIS DE SENSIBILIDAD
Requiere las fases 2 a 5. Usa GDAL, numpy y matplotlib.

1) VALIDACIÓN CON EL SNCZI
   Se descarga del servicio WMS oficial (IDEE / MITECO) la zona inundable de
   T = 100 años (capa NZ.Flood.FluvialT100) en la misma grilla de 10 m y se
   compara con el índice:
     · Curva ROC y AUC (área bajo la curva): probabilidad de que una celda
       inundable según el SNCZI tenga un índice mayor que una que no lo es.
       0,5 = azar; > 0,8 = buena; > 0,9 = excelente.
     · Qué parte de la zona inundable cae en las clases Media, Alta y Muy alta.
   ⚠️ El SNCZI solo estudia algunos tramos (aquí, el Alberche). Las gargantas no
      estudiadas contarían como "no inundables" aunque lo sean, así que se evalúa
      también dentro de un CORREDOR de 1 km alrededor del tramo estudiado.

2) SENSIBILIDAD DE LOS PESOS AHP
   · Una a una: cada peso ×0,8 y ×1,2 (los demás se reescalan para sumar 1).
   · Monte Carlo: 1000 combinaciones con todos los pesos variando ±20 % a la vez.
   Se mide qué porcentaje de la cuenca cambia de clase y cómo varía el AUC.

Resultados: resultados/fase10/ (validacion.txt, roc.png, sensibilidad.png,
            snczi_t100.tif) y visor/datos/validacion.js
Uso: .\\ejecutar_sin_qgis.bat 10_validacion.py
"""
import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from osgeo import gdal
gdal.UseExceptions()
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3, F5 = (P / "resultados" / f for f in ("fase2", "fase3", "fase5"))
SALIDA = P / "resultados" / "fase10"
WMS = "https://servicios.idee.es/wms-inspire/riesgos-naturales/inundaciones"
CAPA = "NZ.Flood.FluvialT100"
CORREDOR_M = 1000
VARIACION = 0.20
N_MONTECARLO = 1000

# Mismas reglas que la fase 5
RECLASIFICACION = {
    "hand": ([1, 3, 6, 12], [5, 4, 3, 2, 1]),
    "distancia": ([25, 50, 100, 200], [5, 4, 3, 2, 1]),
    "pendiente": ([2, 5, 10, 20], [5, 4, 3, 2, 1]),
    "twi": ([6, 8, 10, 12], [1, 2, 3, 4, 5]),
    "escorrentia": ([0.01, 0.1, 1, 10], [1, 2, 3, 4, 5]),
}
PESOS = {"hand": 0.419, "escorrentia": 0.263, "distancia": 0.160, "pendiente": 0.097, "twi": 0.062}
CORTES = [2.0, 2.75, 3.5, 4.25]           # límites de clase (Muy baja … Muy alta)
NOMBRES = ["Muy baja", "Baja", "Media", "Alta", "Muy alta"]

SALIDA.mkdir(parents=True, exist_ok=True)
leer = lambda p: gdal.Open(str(p)).ReadAsArray().astype(np.float32)
ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
piloto = leer(F3 / "piloto.tif") == 1
filas, cols = np.where(piloto)
m = 100
f0, f1 = filas.min() - m, filas.max() + m
c0, c1 = cols.min() - m, cols.max() + m
LIM = (gt[0] + c0 * 10, gt[3] - f1 * 10, gt[0] + c1 * 10, gt[3] - f0 * 10)   # xmin, ymin, xmax, ymax
rec = lambda a: a[f0:f1, c0:c1]
pil = rec(piloto)
alto, ancho = pil.shape

# ---------------- 1. ZONA INUNDABLE OFICIAL (WMS) ----------------
destino = SALIDA / "snczi_t100.tif"
if not destino.exists():
    params = {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": CAPA, "STYLES": "",
              "CRS": "EPSG:25830", "BBOX": ",".join(f"{v:.1f}" for v in LIM),
              "WIDTH": ancho, "HEIGHT": alto, "FORMAT": "image/png", "TRANSPARENT": "TRUE"}
    url = WMS + "?" + urllib.parse.urlencode(params)
    png = SALIDA / "snczi_t100_wms.png"
    req = urllib.request.Request(url, headers={"User-Agent": "visor-inundacion/1.0"})
    png.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    ds = gdal.Open(str(png))
    a = ds.ReadAsArray()
    zona = (a[3] > 0) if a.shape[0] == 4 else (a[:3].min(0) < 250)
    out = gdal.GetDriverByName("GTiff").Create(str(destino), ancho, alto, 1, gdal.GDT_Byte, ["COMPRESS=DEFLATE"])
    out.SetGeoTransform((LIM[0], 10, 0, LIM[3], 0, -10)); out.SetProjection(ref.GetProjection())
    out.GetRasterBand(1).WriteArray(zona.astype(np.uint8)); out = None
    ds = None; png.unlink()
snczi = gdal.Open(str(destino)).ReadAsArray() == 1
print(f"SNCZI T100 dentro del piloto: {(snczi & pil).sum() / 1e4:.2f} km²")

# Corredor: celdas a menos de CORREDOR_M de la zona inundable (distancia euclídea en celdas)
from scipy import ndimage   # incluido con QGIS
dist = ndimage.distance_transform_edt(~snczi) * 10
corredor = pil & (dist <= CORREDOR_M)

# ---------------- 2. NOTAS DE CADA FACTOR ----------------
def nota(valor, factor):
    limites, notas = RECLASIFICACION[factor]
    return np.array(notas, np.float32)[np.digitize(valor, limites)]

notas = {
    "hand": nota(rec(leer(F2 / "hand.tif")), "hand"),
    "distancia": nota(rec(leer(F2 / "distancia_cauce.tif")), "distancia"),
    "pendiente": nota(rec(leer(F2 / "pendiente.tif")), "pendiente"),
    "twi": nota(rec(leer(F2 / "twi.tif")), "twi"),
}
esc = {e: np.abs(rec(leer(F5 / f"escorrentia_aportada_{e}.tif"))) * 100 / 1e6 for e in ("pre", "post")}


def indice(pesos, e="pre"):
    return sum(pesos[k] * v for k, v in notas.items()) + pesos["escorrentia"] * nota(esc[e], "escorrentia")


def auc(valores, positivos, dominio):
    """AUC por rangos (Mann-Whitney), con empates promediados."""
    v = valores[dominio]; y = positivos[dominio]
    orden = np.argsort(v, kind="mergesort")
    vs = v[orden]
    rangos = np.empty(len(v)); i = 0
    # rangos promedio para valores repetidos
    _, inicio, cuenta = np.unique(vs, return_index=True, return_counts=True)
    r = np.empty(len(v))
    for s, n in zip(inicio, cuenta):
        r[s:s + n] = s + (n + 1) / 2
    rangos[orden] = r
    n1 = y.sum(); n0 = len(y) - n1
    return float((rangos[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def curva_roc(valores, positivos, dominio):
    v = valores[dominio]; y = positivos[dominio]
    umbrales = np.unique(v)[::-1]
    tpr = [((v >= u) & y).sum() / y.sum() for u in umbrales]
    fpr = [((v >= u) & ~y).sum() / (~y).sum() for u in umbrales]
    return np.r_[0, fpr, 1], np.r_[0, tpr, 1]


clase = lambda ind: np.digitize(ind, CORTES) + 1

# ---------------- 3. VALIDACIÓN ----------------
base = {e: indice(PESOS, e) for e in ("pre", "post")}
res = {"snczi_km2": round(float((snczi & pil).sum() / 1e4), 2), "corredor_m": CORREDOR_M}
for nombre_dom, dom in (("cuenca", pil), ("corredor", corredor)):
    for e in ("pre", "post"):
        res[f"auc_{nombre_dom}_{e}"] = round(auc(base[e], snczi, dom), 3)
cl = clase(base["pre"])
dentro = snczi & pil
reparto = {NOMBRES[k - 1]: round(float((cl[dentro] == k).mean() * 100), 1) for k in range(1, 6)}
res["snczi_por_clase_pct"] = reparto
res["snczi_en_media_o_mas_pct"] = round(float((cl[dentro] >= 3).mean() * 100), 1)
res["snczi_en_alta_o_mas_pct"] = round(float((cl[dentro] >= 4).mean() * 100), 1)
alta = pil & (cl >= 4)
res["alta_dentro_snczi_pct"] = round(float((alta & snczi).sum() / max(alta.sum(), 1) * 100), 1)

# ---------------- 4. SENSIBILIDAD AHP ----------------
def reescalar(pesos, factor, mult):
    p = dict(pesos); p[factor] *= mult
    resto = 1 - p[factor]; suma_otros = sum(v for k, v in pesos.items() if k != factor)
    for k in p:
        if k != factor:
            p[k] = pesos[k] / suma_otros * resto
    return p

cl_base = clase(base["pre"])[pil]
una_a_una = []
for f in PESOS:
    for mult in (1 - VARIACION, 1 + VARIACION):
        ind = indice(reescalar(PESOS, f, mult), "pre")
        una_a_una.append({"factor": f, "mult": mult,
                          "cambia_clase_pct": round(float((clase(ind)[pil] != cl_base).mean() * 100), 2),
                          "auc_corredor": round(auc(ind, snczi, corredor), 3)})
rng = np.random.default_rng(42)
cambios, aucs = [], []
veces_alta = np.zeros(pil.sum())
for _ in range(N_MONTECARLO):
    w = {k: v * rng.uniform(1 - VARIACION, 1 + VARIACION) for k, v in PESOS.items()}
    s = sum(w.values()); w = {k: v / s for k, v in w.items()}
    ind = indice(w, "pre")
    c_ = clase(ind)[pil]
    cambios.append((c_ != cl_base).mean() * 100)
    aucs.append(auc(ind, snczi, corredor))
    veces_alta += c_ >= 4
res["montecarlo"] = {"n": N_MONTECARLO, "cambia_clase_pct_media": round(float(np.mean(cambios)), 2),
                     "cambia_clase_pct_p95": round(float(np.percentile(cambios, 95)), 2),
                     "auc_corredor_min": round(float(np.min(aucs)), 3),
                     "auc_corredor_max": round(float(np.max(aucs)), 3)}
estable = veces_alta[cl_base >= 4] / N_MONTECARLO
res["alta_estable_pct"] = round(float((estable >= 0.9).mean() * 100), 1)   # siguen en Alta+ en ≥ 90 % de casos
res["una_a_una"] = una_a_una

# ---------------- 5. FIGURAS Y TEXTO ----------------
fig, ax = plt.subplots(figsize=(5.2, 5), dpi=130)
for (nombre_dom, dom, est) in (("Corredor de 1 km", corredor, "-"), ("Toda la cuenca", pil, "--")):
    for e, color in (("pre", "#2f8f6f"), ("post", "#c0392b")):
        x, y = curva_roc(base[e], snczi, dom)
        ax.plot(x, y, est, color=color, lw=1.8,
                label=f"{nombre_dom} · {'antes' if e == 'pre' else 'después'} (AUC {res[f'auc_{('corredor' if dom is corredor else 'cuenca')}_{e}']:.2f})")
ax.plot([0, 1], [0, 1], ":", color="#999", lw=1)
ax.set_xlabel("Falsos positivos (1 − especificidad)"); ax.set_ylabel("Verdaderos positivos (sensibilidad)")
ax.set_title("Índice de susceptibilidad frente a la\nzona inundable oficial SNCZI (T = 100 años)", fontsize=10)
ax.legend(fontsize=7.5, loc="lower right"); ax.grid(alpha=.3)
fig.tight_layout(); fig.savefig(SALIDA / "roc.png"); plt.close(fig)

fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=130)
LEGIBLE = {"hand": "HAND", "escorrentia": "Escorrentía aportada", "distancia": "Distancia al cauce",
           "pendiente": "Pendiente", "twi": "TWI"}
etiquetas = [f"{LEGIBLE[d['factor']]} {'−' if d['mult'] < 1 else '+'}20 %" for d in una_a_una]
ax.barh(etiquetas, [d["cambia_clase_pct"] for d in una_a_una],
        color=["#7fa7d1" if d["mult"] < 1 else "#0d4f7a" for d in una_a_una])
ax.set_xlabel("% de la cuenca que cambia de clase"); ax.invert_yaxis()
ax.set_title("Sensibilidad del índice a los pesos AHP (uno a uno, ±20 %)", fontsize=10)
ax.grid(axis="x", alpha=.3); fig.tight_layout(); fig.savefig(SALIDA / "sensibilidad.png"); plt.close(fig)

lin = ["VALIDACIÓN DEL ÍNDICE DE SUSCEPTIBILIDAD — cuenca piloto",
       f"Zona inundable SNCZI T100 dentro del piloto: {res['snczi_km2']} km² (WMS IDEE, capa {CAPA})", "",
       "AUC (curva ROC):",
       f"  toda la cuenca:     antes {res['auc_cuenca_pre']} · después {res['auc_cuenca_post']}",
       f"  corredor de {CORREDOR_M} m: antes {res['auc_corredor_pre']} · después {res['auc_corredor_post']}", "",
       "Reparto de la zona inundable SNCZI por clase del índice (antes): " +
       ", ".join(f"{k} {v} %" for k, v in reparto.items()),
       f"  en Media o más: {res['snczi_en_media_o_mas_pct']} % · en Alta o más: {res['snczi_en_alta_o_mas_pct']} %",
       f"  de la superficie Alta o Muy alta, dentro del SNCZI: {res['alta_dentro_snczi_pct']} %", "",
       "SENSIBILIDAD AHP (pesos ±20 %):"]
for d in una_a_una:
    lin.append(f"  {d['factor']:12s} ×{d['mult']:.1f}: cambia de clase {d['cambia_clase_pct']:5.2f} % · "
               f"AUC corredor {d['auc_corredor']}")
mc = res["montecarlo"]
lin += [f"  Monte Carlo ({mc['n']} combinaciones): cambia de clase {mc['cambia_clase_pct_media']} % de media "
        f"(p95 {mc['cambia_clase_pct_p95']} %) · AUC corredor {mc['auc_corredor_min']}–{mc['auc_corredor_max']}",
        f"  Celdas Alta/Muy alta que lo siguen siendo en ≥ 90 % de las combinaciones: {res['alta_estable_pct']} %"]
texto = "\n".join(lin)
(SALIDA / "validacion.txt").write_text(texto, encoding="utf-8")
(P / "visor" / "datos" / "validacion.js").write_text(
    "// Generado por qgis/10_validacion.py — no editar a mano\n"
    f"const VALIDACION = {json.dumps(res, ensure_ascii=False)};\n", encoding="utf-8")
print(texto)
