# -*- coding: utf-8 -*-
"""
FASE 3 — CUENCA PILOTO: ALBERCHE ENTRE BURGOHONDO Y NAVALUENGA
Escrito para QGIS 3.44. Requiere los resultados de 02_factores_relieve.py.

Por qué esta zona:
  Los arroyos cercanos a Burgohondo NO se quemaron. En cambio, las gargantas
  que bajan de la sierra por el sur y desembocan en el Alberche entre
  Burgohondo y Navaluenga están quemadas en un 80-90 %. Navaluenga, aguas
  abajo, está casi a ras del río (HAND ≈ 1 m).

Qué se delimita (una "intercuenca"):
  Todo lo que drena al Alberche ENTRE dos puntos del cauce:
    - Punto alto: el Alberche aguas arriba de la garganta quemada principal
      (17 km², 87 % quemada), ya pasadas las confluencias sin quemar
      de Burgohondo.
    - Punto bajo: el Alberche a la altura de Navaluenga.
  Intercuenca = cuenca(punto bajo) − cuenca(punto alto).
  El agua que entra por el punto alto (cuenca alta del Alberche, casi sin
  quemar) se trata como caudal de entrada, no como parte del piloto.

  ⚠️ La cuenca alta del Alberche sigue en la hoja 0555 (no descargada):
     la acumulación del cauce principal está subestimada. No afecta a la
     intercuenca, que queda completa dentro de la hoja 0556.

Uso: igual que 02 (consola de Python de QGIS, o ejecutar_sin_qgis.bat).
Resultados en resultados/fase3/.
"""

import sys
from pathlib import Path

# ---------------- CONFIGURACIÓN ----------------
CARPETA_PROYECTO = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
FASE2 = CARPETA_PROYECTO / "resultados" / "fase2"
SEVERIDAD = CARPETA_PROYECTO / "datos" / "incendio" / "tietar_severidad_20m.tif"
SALIDA = CARPETA_PROYECTO / "resultados" / "fase3"
CRS = "EPSG:25830"
RESOLUCION = 10

# Celdas del cauce del Alberche (centro de celda, EPSG:25830).
# Se obtuvieron siguiendo la red de drenaje de la fase 2; si se cambia el
# MDT o la resolución, hay que volver a buscarlas (deben caer SOBRE el cauce).
PUNTO_ALTO = (350772.5, 4473847.5)   # aguas arriba de la garganta quemada (cota 775 m)
PUNTO_BAJO = (355132.5, 4474427.5)   # Alberche en Navaluenga (cota 750 m)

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
from qgis.core import QgsProject, QgsRasterLayer, QgsVectorLayer
try:
    from qgis.utils import iface
except ImportError:
    iface = None

import numpy as np
from osgeo import gdal
gdal.UseExceptions()

SALIDA.mkdir(parents=True, exist_ok=True)
ruta = lambda n: str(SALIDA / n)
TIFF_OPC = "COMPRESS=DEFLATE|PREDICTOR=2|TILED=YES"
mdt = str(FASE2 / "mdt_10m.tif")
ext = QgsRasterLayer(mdt, "mdt").extent()
grass_comun = {
    "GRASS_REGION_PARAMETER": f"{ext.xMinimum()},{ext.xMaximum()},{ext.yMinimum()},{ext.yMaximum()} [{CRS}]",
    "GRASS_REGION_CELLSIZE_PARAMETER": RESOLUCION,
    "GRASS_RASTER_FORMAT_OPT": TIFF_OPC,
}


# ---------------- 1. CUENCAS DE LOS DOS PUNTOS ----------------
# Mismo resultado que r.watershed + r.water.outlet: desde el punto de salida
# se recorren hacia atrás todas las celdas cuya dirección de flujo apunta a
# una celda ya incluida. (r.water.outlet devolvía rásteres vacíos al usarlo
# desde Processing con el ráster de dirección exportado; esto es equivalente
# y no depende de GRASS.)
from collections import deque

print("▶ Delimitando las cuencas de los dos puntos del Alberche")
leer = lambda p: gdal.Open(p).ReadAsArray()
ref = gdal.Open(mdt)
gt = ref.GetGeoTransform()
DIR = np.abs(leer(str(FASE2 / "direccion.tif"))).astype(np.int16)
# Códigos de dirección de r.watershed: 1 NE, 2 N, 3 NO, 4 O, 5 SO, 6 S, 7 SE, 8 E
MOV = {1: (-1, 1), 2: (-1, 0), 3: (-1, -1), 4: (0, -1), 5: (1, -1), 6: (1, 0), 7: (1, 1), 8: (0, 1)}


def cuenca_de(x, y):
    fila, col = int((gt[3] - y) / RESOLUCION), int((x - gt[0]) / RESOLUCION)
    H, W = DIR.shape
    dentro = np.zeros(DIR.shape, bool)
    dentro[fila, col] = True
    cola = deque([(fila, col)])
    while cola:
        f, c = cola.popleft()
        for codigo, (df, dc) in MOV.items():
            ff, cc = f - df, c - dc          # vecino que, con este código, drena a (f, c)
            if 0 <= ff < H and 0 <= cc < W and not dentro[ff, cc] and DIR[ff, cc] == codigo:
                dentro[ff, cc] = True
                cola.append((ff, cc))
    return dentro


alta = cuenca_de(*PUNTO_ALTO)
baja = cuenca_de(*PUNTO_BAJO)


# ---------------- 2. INTERCUENCA = BAJA − ALTA ----------------
print("▶ Intercuenca (piloto)")
piloto = baja & ~alta

drv = gdal.GetDriverByName("GTiff")
out = drv.Create(ruta("piloto.tif"), ref.RasterXSize, ref.RasterYSize, 1, gdal.GDT_Byte,
                 ["COMPRESS=DEFLATE", "TILED=YES"])
out.SetGeoTransform(ref.GetGeoTransform()); out.SetProjection(ref.GetProjection())
banda = out.GetRasterBand(1); banda.SetNoDataValue(0); banda.WriteArray(piloto.astype(np.uint8))
out = None

piloto_gpkg = processing.run("gdal:polygonize", {
    "INPUT": ruta("piloto.tif"), "BAND": 1, "FIELD": "piloto",
    "EIGHT_CONNECTEDNESS": False, "OUTPUT": ruta("piloto.gpkg"),
})["OUTPUT"]


# ---------------- 3. CARACTERIZACIÓN ----------------
print("▶ Estadísticas")
Z = leer(mdt)
pend = leer(str(FASE2 / "pendiente.tif"))
hand = leer(str(FASE2 / "hand.tif"))
sev = gdal.Warp("", str(SEVERIDAD), format="MEM", resampleAlg="near", xRes=RESOLUCION, yRes=RESOLUCION,
                outputBounds=(gt[0], gt[3] + gt[5] * ref.RasterYSize, gt[0] + gt[1] * ref.RasterXSize, gt[3])
                ).ReadAsArray()

km2 = lambda m: m.sum() * RESOLUCION ** 2 / 1e6
s = sev[piloto]
clases = ["No quemado", "Baja", "Moderada-baja", "Moderada-alta", "Alta"]
lineas = [
    "CUENCA PILOTO — Alberche entre Burgohondo y Navaluenga",
    f"Superficie de la intercuenca: {km2(piloto):.1f} km²",
    f"(Cuenca hasta Navaluenga dentro de la hoja: {km2(baja):.0f} km²; entra por el punto alto: {km2(alta):.0f} km²)",
    f"Cota: {Z[piloto].min():.0f} – {Z[piloto].max():.0f} m (media {Z[piloto].mean():.0f} m)",
    f"Pendiente media: {pend[piloto].mean():.1f}°  ·  % con pendiente > 30°: {(pend[piloto] > 30).mean() * 100:.0f} %",
    f"Superficie con HAND < 5 m (fondo de valle): {km2(piloto & (hand < 5)):.2f} km²",
    "Severidad del incendio:",
]
for i, n in enumerate(clases):
    lineas.append(f"   {n:<14} {(s == i).mean() * 100:5.1f} %")
lineas.append(f"   {'Sin dato':<14} {(~np.isin(s, [0, 1, 2, 3, 4])).mean() * 100:5.1f} %  (agua, urbano o fuera del perímetro)")
lineas.append(f"   Quemado total: {np.isin(s, [1, 2, 3, 4]).mean() * 100:.0f} %  ·  "
              f"severidad moderada-alta o alta: {np.isin(s, [3, 4]).mean() * 100:.0f} %")
lineas.append("(Comparación: la cuenca que entra por el punto alto está quemada en un "
              f"{np.isin(sev[alta], [1, 2, 3, 4]).mean() * 100:.0f} %)")

texto = "\n".join(lineas)
print("\n" + texto)
(SALIDA / "resumen_piloto.txt").write_text(texto, encoding="utf-8")

if iface is not None:
    QgsProject.instance().addMapLayer(QgsVectorLayer(piloto_gpkg, "Cuenca piloto", "ogr"))
