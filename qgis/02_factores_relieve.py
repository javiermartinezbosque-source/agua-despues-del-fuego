# -*- coding: utf-8 -*-
"""
FASE 2 — FACTORES DEL RELIEVE Y SUBCUENCAS
Incendio de Burgohondo – Valle del Tiétar (Ávila), 2026
Escrito para QGIS 3.44 (usa los algoritmos de GRASS que trae QGIS).

Entrada:
  - MDT05 del CNIG (una o varias hojas) en datos/mdt05/
  - Opcional: severidad de la fase 1 (GEE) en datos/incendio/tietar_severidad_20m.tif

Qué hace:
  1. Une las hojas del MDT05 y las remuestrea a 10 m (media). 5 m es más
     detalle del que necesita un índice de susceptibilidad y multiplica
     por 4 el tiempo de cálculo.
  2. r.watershed (GRASS): acumulación de flujo (MFD), dirección, subcuencas
     y TWI (índice topográfico de humedad, ln(a / tan b)).
  3. r.stream.extract: red de drenaje (cauces con cuenca ≥ UMBRAL_CAUCE_KM2).
  4. Pendiente en grados.
  5. Distancia a cauces y HAND (altura sobre el cauce más cercano).
     ⚠️ HAND aproximado: se usa el cauce más cercano en línea recta, no el
     que se alcanza siguiendo el flujo. En valles encajados la diferencia es
     pequeña; en divisorias anchas puede asignar el cauce del valle vecino.
  6. Subcuencas vectorizadas con su superficie, pendiente y TWI medios,
     si tocan el borde del MDT (incompletas) y, si existe la capa de
     severidad, el % quemado y el % de severidad alta.
  7. Propone candidatas a subcuenca piloto.

Uso:
  A) Desde QGIS: Complementos > Consola de Python > Mostrar editor >
     abrir este archivo > Ejecutar. Las capas se cargan en el proyecto.
  B) Sin abrir QGIS (PowerShell, desde la carpeta qgis/):
     .\\ejecutar_sin_qgis.bat 02_factores_relieve.py

Resultados en resultados/fase2/.

⚠️ Factores para un índice ORIENTATIVO de susceptibilidad. No sustituye
   a la cartografía oficial de zonas inundables (SNCZI).
"""

import sys
from pathlib import Path

# ---------------- CONFIGURACIÓN ----------------
CARPETA_PROYECTO = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
CARPETA_MDT = CARPETA_PROYECTO / "datos" / "mdt05"
SEVERIDAD = CARPETA_PROYECTO / "datos" / "incendio" / "tietar_severidad_20m.tif"
SALIDA = CARPETA_PROYECTO / "resultados" / "fase2"

RESOLUCION = 10            # metros
UMBRAL_CAUCE_KM2 = 0.25    # cuenca mínima para que empiece un cauce
UMBRAL_CUENCA_KM2 = 2.0    # tamaño mínimo de las subcuencas de r.watershed
CRS = "EPSG:25830"

# Rango de tamaños razonable para la subcuenca piloto
PILOTO_MIN_KM2 = 2
PILOTO_MAX_KM2 = 40

QGIS_DIR = Path(r"C:\Program Files\QGIS 3.44.15")


# ---------------- ARRANQUE (solo si se ejecuta fuera de QGIS) ----------------
from qgis.core import QgsApplication

_app = None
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
from qgis.core import (
    QgsGeometry,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
)

try:
    from qgis.utils import iface
except ImportError:
    iface = None

SALIDA.mkdir(parents=True, exist_ok=True)
celdas = lambda km2: int(km2 * 1e6 / RESOLUCION ** 2)
ruta = lambda nombre: str(SALIDA / nombre)
TIFF_OPC = "COMPRESS=DEFLATE|PREDICTOR=2|TILED=YES"


def paso(texto):
    print(f"\n▶ {texto}")


# ---------------- 1. MDT: UNIR HOJAS Y REMUESTREAR ----------------
hojas = sorted(str(p) for p in CARPETA_MDT.glob("*.tif"))
if not hojas:
    raise FileNotFoundError(f"No hay hojas del MDT05 en {CARPETA_MDT}")
print("Hojas del MDT05:", [Path(h).name for h in hojas])

paso("Uniendo hojas y remuestreando a %d m" % RESOLUCION)
vrt = processing.run("gdal:buildvirtualraster", {
    "INPUT": hojas, "RESOLUTION": 0, "SEPARATE": False,
    "SRC_NODATA": "-32767", "OUTPUT": ruta("mdt_hojas.vrt"),
})["OUTPUT"]

mdt = processing.run("gdal:warpreproject", {
    "INPUT": vrt, "SOURCE_CRS": CRS, "TARGET_CRS": CRS,
    "RESAMPLING": 5,                 # 5 = media
    "NODATA": -32767, "TARGET_RESOLUTION": RESOLUCION,
    "DATA_TYPE": 6,                  # Float32
    "OPTIONS": TIFF_OPC, "OUTPUT": ruta("mdt_10m.tif"),
})["OUTPUT"]

capa_mdt = QgsRasterLayer(mdt, "mdt")
ext = capa_mdt.extent()
region = f"{ext.xMinimum()},{ext.xMaximum()},{ext.yMinimum()},{ext.yMaximum()} [{CRS}]"
grass_comun = {
    "GRASS_REGION_PARAMETER": region,
    "GRASS_REGION_CELLSIZE_PARAMETER": RESOLUCION,
    "GRASS_RASTER_FORMAT_OPT": TIFF_OPC,
}


# ---------------- 2. r.watershed ----------------
paso("r.watershed: acumulación, dirección, subcuencas y TWI (tarda unos minutos)")
ws = processing.run("grass:r.watershed", {
    "elevation": mdt,
    "threshold": celdas(UMBRAL_CUENCA_KM2),
    "convergence": 5,
    "memory": 2000,
    "-s": False, "-m": False, "-a": True, "-b": True,
    "accumulation": ruta("acumulacion.tif"),
    "drainage": ruta("direccion.tif"),
    "basin": ruta("subcuencas.tif"),
    "tci": ruta("twi.tif"),
    **grass_comun,
})


# ---------------- 3. RED DE DRENAJE ----------------
paso("r.stream.extract: cauces con cuenca ≥ %.2f km²" % UMBRAL_CAUCE_KM2)
cauces = processing.run("grass:r.stream.extract", {
    "elevation": mdt,
    "accumulation": ws["accumulation"],
    "threshold": celdas(UMBRAL_CAUCE_KM2),
    "stream_length": 5,
    "memory": 2000,
    "stream_raster": ruta("cauces.tif"),
    "stream_vector": ruta("cauces.gpkg"),
    "GRASS_OUTPUT_TYPE_PARAMETER": 2,   # líneas
    **grass_comun,
})


# ---------------- 4. PENDIENTE ----------------
paso("Pendiente (grados)")
pendiente = processing.run("native:slope", {
    "INPUT": mdt, "Z_FACTOR": 1, "OUTPUT": ruta("pendiente.tif"),
})["OUTPUT"]


# ---------------- 5. DISTANCIA A CAUCES Y HAND ----------------
paso("Distancia a cauces y HAND")
# Cota del MDT solo en las celdas de cauce (fuera de los cauces = NoData)
cota_cauce = processing.run("gdal:rastercalculator", {
    "INPUT_A": mdt, "BAND_A": 1,
    "INPUT_B": cauces["stream_raster"], "BAND_B": 1,
    "FORMULA": "A + B * 0",
    "NO_DATA": -9999, "RTYPE": 5,
    "OPTIONS": TIFF_OPC, "OUTPUT": ruta("cota_cauce.tif"),
})["OUTPUT"]

crece = processing.run("grass:r.grow.distance", {
    "input": cota_cauce, "metric": 0, "-m": True,
    "distance": ruta("distancia_cauce.tif"),
    "value": ruta("cota_cauce_cercano.tif"),
    **grass_comun,
})

hand = processing.run("gdal:rastercalculator", {
    "INPUT_A": mdt, "BAND_A": 1,
    "INPUT_B": crece["value"], "BAND_B": 1,
    "FORMULA": "(A - B) * (A > B)",
    "NO_DATA": -9999, "RTYPE": 5,
    "OPTIONS": TIFF_OPC, "OUTPUT": ruta("hand.tif"),
})["OUTPUT"]


# ---------------- 6. SUBCUENCAS VECTORIALES ----------------
paso("Vectorizando subcuencas y calculando estadísticas")
poligonos = processing.run("gdal:polygonize", {
    "INPUT": ws["basin"], "BAND": 1, "FIELD": "cuenca",
    "EIGHT_CONNECTEDNESS": False, "OUTPUT": "TEMPORARY_OUTPUT",
})["OUTPUT"]
cuencas = processing.run("native:dissolve", {
    "INPUT": poligonos, "FIELD": ["cuenca"], "OUTPUT": "TEMPORARY_OUTPUT",
})["OUTPUT"]

# Superficie y si toca el borde del MDT (= subcuenca incompleta)
interior = QgsRectangle(ext)
interior.grow(-3 * RESOLUCION)
wkt_interior = QgsGeometry.fromRect(interior).asWkt()
cuencas = processing.run("native:fieldcalculator", {
    "INPUT": cuencas, "FIELD_NAME": "area_km2", "FIELD_TYPE": 0,
    "FIELD_LENGTH": 10, "FIELD_PRECISION": 2,
    "FORMULA": "$area / 1e6", "OUTPUT": "TEMPORARY_OUTPUT",
})["OUTPUT"]
cuencas = processing.run("native:fieldcalculator", {
    "INPUT": cuencas, "FIELD_NAME": "incompleta", "FIELD_TYPE": 6,   # booleano
    "FORMULA": f"NOT contains(geom_from_wkt('{wkt_interior}'), $geometry)",
    "OUTPUT": "TEMPORARY_OUTPUT",
})["OUTPUT"]

# Pendiente, TWI y HAND medios (2 = media)
for raster, prefijo in [(pendiente, "pend_"), (ws["tci"], "twi_"), (hand, "hand_")]:
    cuencas = processing.run("native:zonalstatisticsfb", {
        "INPUT": cuencas, "INPUT_RASTER": raster, "RASTER_BAND": 1,
        "COLUMN_PREFIX": prefijo, "STATISTICS": [2],
        "OUTPUT": "TEMPORARY_OUTPUT",
    })["OUTPUT"]

# Severidad del incendio (si ya se descargó de Drive)
hay_severidad = SEVERIDAD.exists()
if hay_severidad:
    cuencas = processing.run("native:zonalhistogram", {
        "INPUT_RASTER": str(SEVERIDAD), "RASTER_BAND": 1,
        "INPUT_VECTOR": cuencas, "COLUMN_PREFIX": "sev_",
        "OUTPUT": "TEMPORARY_OUTPUT",
    })["OUTPUT"]
    # % sobre la superficie de la cuenca (píxeles de 20 m = 0,0004 km²)
    for campo, expr in [
        ("pct_quemado", "coalesce(\"sev_1\",0)+coalesce(\"sev_2\",0)+coalesce(\"sev_3\",0)+coalesce(\"sev_4\",0)"),
        ("pct_sev_alta", "coalesce(\"sev_3\",0)+coalesce(\"sev_4\",0)"),
    ]:
        cuencas = processing.run("native:fieldcalculator", {
            "INPUT": cuencas, "FIELD_NAME": campo, "FIELD_TYPE": 0,
            "FIELD_LENGTH": 6, "FIELD_PRECISION": 1,
            "FORMULA": f"round(100 * ({expr}) * 0.0004 / \"area_km2\", 1)",
            "OUTPUT": "TEMPORARY_OUTPUT",
        })["OUTPUT"]
else:
    print(f"   (Sin severidad: no se encontró {SEVERIDAD.name}. "
          "Se añadirá al volver a ejecutar cuando esté descargada.)")

subcuencas_gpkg = processing.run("native:savefeatures", {
    "INPUT": cuencas, "OUTPUT": ruta("subcuencas.gpkg"),
})["OUTPUT"]


# ---------------- 7. CANDIDATAS A SUBCUENCA PILOTO ----------------
capa = QgsVectorLayer(subcuencas_gpkg, "subcuencas", "ogr")
candidatas = [
    f for f in capa.getFeatures()
    if not f["incompleta"] and PILOTO_MIN_KM2 <= f["area_km2"] <= PILOTO_MAX_KM2
]
clave = (lambda f: f["pct_sev_alta"] or 0) if hay_severidad else (lambda f: f["pend_mean"] or 0)
candidatas.sort(key=clave, reverse=True)

print("\n================ RESUMEN ================")
print(f"Subcuencas: {capa.featureCount()}  ·  completas entre "
      f"{PILOTO_MIN_KM2} y {PILOTO_MAX_KM2} km²: {len(candidatas)}")
print("Candidatas a piloto (ordenadas por "
      + ("% de severidad alta" if hay_severidad else "pendiente media") + "):")
cab = "cuenca  km²    pend°  TWI   HAND m" + ("  %quem  %alta" if hay_severidad else "")
print(cab)
for f in candidatas[:10]:
    fila = (f"{f['cuenca']:>6}  {f['area_km2']:5.1f}  {f['pend_mean']:5.1f}  "
            f"{f['twi_mean']:4.1f}  {f['hand_mean']:6.1f}")
    if hay_severidad:
        fila += f"  {f['pct_quemado'] or 0:5.1f}  {f['pct_sev_alta'] or 0:5.1f}"
    print(fila)
print(f"\nResultados en {SALIDA}")


# ---------------- 8. CARGAR EN EL PROYECTO (solo dentro de QGIS) ----------------
if iface is not None:
    proyecto = QgsProject.instance()
    for nombre, archivo in [
        ("MDT 10 m", mdt), ("Pendiente (°)", pendiente), ("TWI", ws["tci"]),
        ("HAND (m)", hand), ("Distancia a cauce (m)", crece["distance"]),
    ]:
        proyecto.addMapLayer(QgsRasterLayer(archivo, nombre), True)
    proyecto.addMapLayer(QgsVectorLayer(subcuencas_gpkg, "Subcuencas", "ogr"))
    proyecto.addMapLayer(QgsVectorLayer(cauces["stream_vector"], "Cauces", "ogr"))

# Fuera de QGIS no se llama a exitQgis(): en Windows a veces se cuelga al
# cerrar GRASS, aunque los resultados ya están guardados.
