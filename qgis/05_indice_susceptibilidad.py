# -*- coding: utf-8 -*-
"""
FASE 5 — ÍNDICE DE SUSCEPTIBILIDAD A INUNDACIÓN, ANTES Y DESPUÉS DEL INCENDIO
Escrito para QGIS 3.44. Requiere las fases 2, 3 y 4.

Idea:
  Cada celda recibe una nota de 1 (muy baja) a 5 (muy alta) en cinco factores,
  y el índice es la suma ponderada (pesos AHP). Cuatro factores dependen solo
  del relieve y son iguales en los dos escenarios. El quinto, la ESCORRENTÍA
  APORTADA AGUAS ARRIBA, cambia con el incendio:

    1. C = coeficiente de escorrentía de la norma 5.2-IC en cada celda, con
       el P0 de la fase 4 y la lluvia de diseño (PD_T100 · Kα):
           si P > P0:  C = (P/P0 − 1)(P/P0 + 23) / (P/P0 + 11)²   ;  si no, C = 0
    2. r.watershed acumula C aguas abajo (parámetro "flow"): el resultado es el
       área "efectiva" que aporta escorrentía a cada celda (km² · C).
  Así, un cauce que recibe agua de laderas quemadas sube de nota aunque él
  mismo no se haya quemado.

  PD_T100 y BETA se leen de resultados/fase4/parametros_norma.json, que calcula la
  fase 4b con valores de norma (mapa de máximas lluvias diarias y tabla 2.5 de la
  5.2-IC: región 31, β = βm · F100). Si ese archivo no existe se usan 110 mm y β = 1.

Pesos AHP: se calculan con la matriz de comparación de abajo (editable) y
se informa la razón de consistencia (debe ser < 0,10).

Uso: igual que las fases anteriores. Resultados en resultados/fase5/.
⚠️ Índice ORIENTATIVO. No sustituye a la cartografía oficial (SNCZI).
"""

import sys
from pathlib import Path

import numpy as np

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
FASE2, FASE3, FASE4 = (P / "resultados" / f for f in ("fase2", "fase3", "fase4"))
SALIDA = P / "resultados" / "fase5"
CRS, RES = "EPSG:25830", 10

PD_T100, BETA = 110.0, 1.0          # valores provisionales, por si falta la fase 4b
_norma = FASE4 / "parametros_norma.json"
if _norma.exists():
    import json
    _t100 = json.loads(_norma.read_text(encoding="utf-8"))["T"]["100"]
    PD_T100, BETA = _t100["Pd_mm"], _t100["beta"]["central"]
AREA_KALFA = 40.0   # km² de la cuenca piloto, para el factor de reducción areal

# Reclasificación de cada factor: (límites, notas). Nota i si valor < límite i.
RECLASIFICACION = {
    "hand":       ([1, 3, 6, 12],          [5, 4, 3, 2, 1]),   # m sobre el cauce
    "distancia":  ([25, 50, 100, 200],     [5, 4, 3, 2, 1]),   # m al cauce
    "pendiente":  ([2, 5, 10, 20],         [5, 4, 3, 2, 1]),   # grados
    "twi":        ([6, 8, 10, 12],         [1, 2, 3, 4, 5]),
    "escorrentia": ([0.01, 0.1, 1, 10],    [1, 2, 3, 4, 5]),   # km² efectivos aguas arriba
}

# Matriz AHP (escala de Saaty). Orden de filas y columnas:
FACTORES = ["hand", "escorrentia", "distancia", "pendiente", "twi"]
AHP = np.array([
    #  hand  esc   dist  pend  twi
    [1,    2,    3,    4,    5],      # hand
    [1/2,  1,    2,    3,    4],      # escorrentía aportada
    [1/3,  1/2,  1,    2,    3],      # distancia a cauce
    [1/4,  1/3,  1/2,  1,    2],      # pendiente
    [1/5,  1/4,  1/3,  1/2,  1],      # TWI
])
CLASES = [(2.0, "Muy baja"), (2.75, "Baja"), (3.5, "Media"), (4.25, "Alta"), (9, "Muy alta")]

QGIS_DIR = Path(r"C:\Program Files\QGIS 3.44.15")

# ---------------- ARRANQUE (solo fuera de QGIS) ----------------
from qgis.core import QgsApplication
if QgsApplication.instance() is None:
    QgsApplication.setPrefixPath(str(QGIS_DIR / "apps" / "qgis-ltr"), True)
    _app = QgsApplication([], False)
    _app.initQgis()
    sys.path.append(str(QGIS_DIR / "apps" / "qgis-ltr" / "python" / "plugins"))
    from processing.core.Processing import Processing
    Processing.initialize()
    from grassprovider.grass_provider import GrassProvider
    QgsApplication.processingRegistry().addProvider(GrassProvider())

import processing
from osgeo import gdal
gdal.UseExceptions()
try:
    from qgis.utils import iface
except ImportError:
    iface = None

SALIDA.mkdir(parents=True, exist_ok=True)
ref = gdal.Open(str(FASE2 / "mdt_10m.tif"))
gt, proj, NY, NX = ref.GetGeoTransform(), ref.GetProjection(), ref.RasterYSize, ref.RasterXSize
leer = lambda p: gdal.Open(str(p)).ReadAsArray().astype(np.float32)


def guardar(nombre, arr, tipo=gdal.GDT_Float32, nodata=-9999):
    d = gdal.GetDriverByName("GTiff").Create(str(SALIDA / nombre), NX, NY, 1, tipo,
                                             ["COMPRESS=DEFLATE", "TILED=YES"])
    d.SetGeoTransform(gt); d.SetProjection(proj)
    b = d.GetRasterBand(1); b.SetNoDataValue(nodata); b.WriteArray(arr); d = None
    return str(SALIDA / nombre)


# ---------------- 1. PESOS AHP ----------------
autoval, autovec = np.linalg.eig(AHP)
i = np.argmax(autoval.real)
pesos = np.abs(autovec[:, i].real); pesos /= pesos.sum()
n = len(FACTORES)
ic = (autoval[i].real - n) / (n - 1)
rc = ic / {3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32}[n]
PESOS = dict(zip(FACTORES, pesos))
print("Pesos AHP:", {k: round(v, 3) for k, v in PESOS.items()}, f"· razón de consistencia {rc:.3f}")
if rc >= 0.10:
    print("⚠️ La matriz AHP no es consistente (RC ≥ 0,10): revisar las comparaciones.")


def nota(valor, factor):
    limites, notas = RECLASIFICACION[factor]
    return np.array(notas, np.float32)[np.digitize(valor, limites)]


# ---------------- 2. FACTORES FIJOS ----------------
print("▶ Factores del relieve")
fijos = {
    "hand": leer(FASE2 / "hand.tif"),
    "distancia": leer(FASE2 / "distancia_cauce.tif"),
    "pendiente": leer(FASE2 / "pendiente.tif"),
    "twi": leer(FASE2 / "twi.tif"),
}
valido = np.all([np.isfinite(v) & (v > -9999) for v in fijos.values()], axis=0)
parcial = sum(PESOS[k] * nota(v, k) for k, v in fijos.items())


# ---------------- 3. ESCORRENTÍA APORTADA, POR ESCENARIO ----------------
k_alfa = 1 - np.log10(AREA_KALFA) / 15          # factor de reducción areal (5.2-IC)
P_DISENO = PD_T100 * k_alfa
print(f"▶ Lluvia de diseño: {PD_T100} mm × Kα {k_alfa:.3f} = {P_DISENO:.1f} mm  (β = {BETA})")
ext = ref.GetGeoTransform()
region = f"{gt[0]},{gt[0] + gt[1] * NX},{gt[3] + gt[5] * NY},{gt[3]} [{CRS}]"
piloto = gdal.Open(str(FASE3 / "piloto.tif")).ReadAsArray() == 1

resultados = {}
for esc in ("pre", "post"):
    p0 = leer(FASE4 / f"p0_{esc}.tif") * BETA
    r = np.where(p0 > 0, P_DISENO / np.maximum(p0, 1e-6), 0)
    C = np.where(r > 1, (r - 1) * (r + 23) / (r + 11) ** 2, 0).astype(np.float32)
    C[p0 == 0] = 1.0                       # agua y superficies impermeables
    C[p0 < -9000] = 0
    ruta_c = guardar(f"coef_escorrentia_{esc}.tif", C)
    print(f"▶ r.watershed acumulando C ({esc}) — tarda unos minutos")
    acc = processing.run("grass:r.watershed", {
        "elevation": str(FASE2 / "mdt_10m.tif"), "flow": ruta_c,
        "convergence": 5, "memory": 2000, "-a": True, "-b": True,
        "accumulation": str(SALIDA / f"escorrentia_aportada_{esc}.tif"),
        "GRASS_REGION_PARAMETER": region, "GRASS_REGION_CELLSIZE_PARAMETER": RES,
        "GRASS_RASTER_FORMAT_OPT": "COMPRESS=DEFLATE|TILED=YES",
    })["accumulation"]
    esc_km2 = np.abs(leer(acc)) * RES ** 2 / 1e6
    indice = parcial + PESOS["escorrentia"] * nota(esc_km2, "escorrentia")
    indice[~valido] = -9999
    guardar(f"indice_{esc}.tif", indice)
    clase = np.digitize(indice, [c[0] for c in CLASES[:-1]]).astype(np.uint8) + 1
    clase[~valido] = 0
    guardar(f"clase_{esc}.tif", clase, gdal.GDT_Byte, 0)
    resultados[esc] = (indice, clase, C)

dif = np.where(valido, resultados["post"][0] - resultados["pre"][0], -9999)
guardar("diferencia_post_menos_pre.tif", dif)


# ---------------- 4. RESUMEN ----------------
lineas = ["ÍNDICE DE SUSCEPTIBILIDAD A INUNDACIÓN — cuenca piloto (orientativo)",
          f"Pesos AHP: " + ", ".join(f"{k} {v:.2f}" for k, v in PESOS.items()) + f"  (RC = {rc:.3f})",
          f"Lluvia de diseño {P_DISENO:.0f} mm (PD_T100 {PD_T100} mm, Kα {k_alfa:.3f}), β = {BETA}", "",
          f"C medio en la cuenca: antes {resultados['pre'][2][piloto].mean():.3f}  ·  "
          f"después {resultados['post'][2][piloto].mean():.3f}", "",
          f"{'Clase':<10}{'antes (km²)':>12}{'después (km²)':>15}"]
for i, (_, nombre) in enumerate(CLASES, start=1):
    a = (resultados["pre"][1][piloto] == i).sum() * RES ** 2 / 1e6
    b = (resultados["post"][1][piloto] == i).sum() * RES ** 2 / 1e6
    lineas.append(f"{nombre:<10}{a:12.2f}{b:15.2f}")
sube = (resultados["post"][1] > resultados["pre"][1]) & piloto
lineas.append(f"\nSuperficie que sube de clase tras el incendio: {sube.sum() * RES ** 2 / 1e6:.2f} km²")
texto = "\n".join(lineas)
print("\n" + texto)
(SALIDA / "resumen_indice.txt").write_text(texto, encoding="utf-8")

if iface is not None:
    from qgis.core import QgsProject, QgsRasterLayer
    for esc in ("pre", "post"):
        QgsProject.instance().addMapLayer(QgsRasterLayer(str(SALIDA / f"clase_{esc}.tif"),
                                                         f"Susceptibilidad ({esc})"))
