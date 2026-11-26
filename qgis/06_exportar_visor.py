# -*- coding: utf-8 -*-
"""
FASE 6 — EXPORTAR CAPAS PARA EL VISOR WEB (Leaflet)
Requiere las fases 2 a 5. Usa solo GDAL y numpy.

Convierte los rásteres a imágenes PNG con transparencia en Web Mercator
(EPSG:3857, el sistema de los mapas web) y guarda sus límites en
coordenadas geográficas para colocarlas con L.imageOverlay. Los vectores
(cuenca, cauces, pueblos) se exportan a GeoJSON en EPSG:4326.

Todo va a visor/datos/, más un archivo visor/datos/capas.js con los
límites y los números del resumen (así el visor funciona sin servidor).

Uso: .\\ejecutar_sin_qgis.bat 06_exportar_visor.py
"""
import csv
import json
from pathlib import Path

import numpy as np
from osgeo import gdal, ogr, osr
gdal.UseExceptions(); ogr.UseExceptions()

P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3, F4, F5 = (P / "resultados" / f for f in ("fase2", "fase3", "fase4", "fase5"))
SALIDA = P / "visor" / "datos"
SALIDA.mkdir(parents=True, exist_ok=True)

ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
leer = lambda p: gdal.Open(str(p)).ReadAsArray()
piloto = leer(F3 / "piloto.tif") == 1

# Recorte: la cuenca piloto con 1 km de margen
filas, cols = np.where(piloto)
m = 100
f0, f1 = max(filas.min() - m, 0), min(filas.max() + m, ref.RasterYSize)
c0, c1 = max(cols.min() - m, 0), min(cols.max() + m, ref.RasterXSize)
LIM_25830 = (gt[0] + c0 * 10, gt[3] - f1 * 10, gt[0] + c1 * 10, gt[3] - f0 * 10)


def png(nombre, rgba):
    """rgba: array (4, filas, cols) uint8 en la grilla de 10 m (recortada).
    Se reproyecta a EPSG:3857 y se guarda como PNG. Devuelve [[S, O], [N, E]]."""
    h, w = rgba.shape[1:]
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 4, gdal.GDT_Byte)
    mem.SetGeoTransform((LIM_25830[0], 10, 0, LIM_25830[3], 0, -10))
    mem.SetProjection(ref.GetProjection())
    for i in range(4):
        mem.GetRasterBand(i + 1).WriteArray(rgba[i])
    mem.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
    merc = gdal.Warp("", mem, format="MEM", dstSRS="EPSG:3857", xRes=10, yRes=10,
                     resampleAlg="near", dstAlpha=False)
    gdal.Translate(str(SALIDA / f"{nombre}.png"), merc, format="PNG")
    g = merc.GetGeoTransform()
    x0, y1 = g[0], g[3]; x1 = x0 + g[1] * merc.RasterXSize; y0 = y1 + g[5] * merc.RasterYSize
    src = osr.SpatialReference(); src.ImportFromEPSG(3857); src.SetAxisMappingStrategy(0)
    wgs = osr.SpatialReference(); wgs.ImportFromEPSG(4326); wgs.SetAxisMappingStrategy(0)
    t = osr.CoordinateTransformation(src, wgs)
    o, s, _ = t.TransformPoint(x0, y0); e, n, _ = t.TransformPoint(x1, y1)
    return [[round(s, 6), round(o, 6)], [round(n, 6), round(e, 6)]]


def colorear(clases, paleta, mascara, alfa=200):
    """clases: array de enteros; paleta: {valor: '#rrggbb'}"""
    rgba = np.zeros((4,) + clases.shape, np.uint8)
    for v, hexa in paleta.items():
        sel = (clases == v) & mascara
        for i in range(3):
            rgba[i][sel] = int(hexa[1 + 2 * i: 3 + 2 * i], 16)
        rgba[3][sel] = alfa
    return rgba


rec = lambda a: a[f0:f1, c0:c1]
pil = rec(piloto)
capas = {}

# Susceptibilidad: antes y después (solo dentro del piloto)
# "Muy baja" (1) queda transparente: cubre casi toda la cuenca y taparía la ortofoto.
PALETA_CLASES = {2: "#a6d96a", 3: "#fee08b", 4: "#f46d43", 5: "#a50026"}
for esc in ("pre", "post"):
    cl = rec(leer(F5 / f"clase_{esc}.tif"))
    capas[f"clase_{esc}"] = png(f"clase_{esc}", colorear(cl, PALETA_CLASES, pil, 190))

# Severidad del incendio (en todo el recorte)
sev = gdal.Warp("", str(P / "datos" / "incendio" / "tietar_severidad_20m.tif"), format="MEM",
                outputBounds=LIM_25830, xRes=10, yRes=10, resampleAlg="near").ReadAsArray()
capas["severidad"] = png("severidad", colorear(
    sev, {1: "#fee08b", 2: "#fdae61", 3: "#f46d43", 4: "#a50026"}, np.ones_like(pil), 170))

# Aumento de la escorrentía aportada (solo red de drenaje del piloto)
e_pre = np.abs(rec(leer(F5 / "escorrentia_aportada_pre.tif"))) * 100 / 1e6
e_post = np.abs(rec(leer(F5 / "escorrentia_aportada_post.tif"))) * 100 / 1e6
red = pil & (e_pre >= 0.05)
aum = np.where(red, (e_post / np.maximum(e_pre, 1e-9) - 1) * 100, 0)
clase_aum = np.digitize(aum, [5, 25, 50, 75]) * red        # 0 sin dato / 1 <5 % ... 5 ≥75 %
# Engrosar la red (1 celda alrededor) para que se vea en la pantalla
grueso = clase_aum.copy()
for df, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
    desplazada = np.roll(np.roll(clase_aum, df, 0), dc, 1)
    grueso = np.maximum(grueso, desplazada)
capas["aumento"] = png("aumento_escorrentia", colorear(
    # Escala violeta, para no confundirla con los rojos de la susceptibilidad
    grueso, {1: "#efedf5", 2: "#bcbddc", 3: "#9e9ac8", 4: "#6a51a3", 5: "#3f007d"}, grueso > 0, 235))


# ---------------- VECTORES ----------------
def a_geojson(origen, nombre, filtro=None, simplificar=None):
    ds = gdal.VectorTranslate(str(SALIDA / f"{nombre}.geojson"), str(origen), format="GeoJSON",
                              dstSRS="EPSG:4326", where=filtro, simplifyTolerance=simplificar,
                              layerCreationOptions=["COORDINATE_PRECISION=5", "RFC7946=YES"])
    ds = None

a_geojson(F3 / "piloto.gpkg", "cuenca_piloto", simplificar=10)

# Cauces del piloto (recortados a la cuenca)
ds_cuenca = ogr.Open(str(F3 / "piloto.gpkg"))
geom_cuenca = None
for f in ds_cuenca.GetLayer(0):
    g = f.GetGeometryRef().Clone()
    geom_cuenca = g if geom_cuenca is None else geom_cuenca.Union(g)
zona = geom_cuenca.Buffer(200)
xmin, xmax, ymin, ymax = zona.GetEnvelope()
gdal.VectorTranslate(str(SALIDA / "cauces.geojson"), str(F2 / "cauces.gpkg"), format="GeoJSON",
                     dstSRS="EPSG:4326", spatFilter=(xmin, ymin, xmax, ymax),
                     clipSrc=zona.ExportToWkt(), simplifyTolerance=5,
                     layerCreationOptions=["COORDINATE_PRECISION=5", "RFC7946=YES"])

# Pueblos, con los valores del análisis en su posición
src = osr.SpatialReference(); src.ImportFromEPSG(25830); src.SetAxisMappingStrategy(0)
wgs = osr.SpatialReference(); wgs.ImportFromEPSG(4326); wgs.SetAxisMappingStrategy(0)
t = osr.CoordinateTransformation(src, wgs)
hand, dist = leer(F2 / "hand.tif"), leer(F2 / "distancia_cauce.tif")
cl_pre, cl_post = leer(F5 / "clase_pre.tif"), leer(F5 / "clase_post.tif")
NOMBRES = ["", "Muy baja", "Baja", "Media", "Alta", "Muy alta"]
pueblos = []
with open(P / "datos" / "pueblos_0556.csv", encoding="utf-8") as fh:
    for r in csv.DictReader(fh):
        x, y = float(r["x_25830"]), float(r["y_25830"])
        f, c = int((gt[3] - y) / 10), int((x - gt[0]) / 10)
        if not (f0 <= f < f1 and c0 <= c < c1) or r["tipo"] != "village":
            continue
        lon, lat, _ = t.TransformPoint(x, y)
        pueblos.append({"type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                        "properties": {"nombre": r["nombre"], "hand": round(float(hand[f, c]), 1),
                                       "distancia": round(float(dist[f, c])),
                                       "dentro_piloto": bool(piloto[f, c]),
                                       "clase_pre": NOMBRES[int(cl_pre[f, c])] if piloto[f, c] else None,
                                       "clase_post": NOMBRES[int(cl_post[f, c])] if piloto[f, c] else None}})
(SALIDA / "pueblos.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": pueblos},
                                                   ensure_ascii=False), encoding="utf-8")

# ---------------- capas.js: límites y resumen ----------------
aum = json.loads((F5 / "escorrentia_puntos.json").read_text(encoding="utf-8"))      # fase 5b
norma = json.loads((F4 / "parametros_norma.json").read_text(encoding="utf-8"))       # fase 4b
t100 = norma["T"]["100"]
resumen = {
    "superficie_km2": 39.9, "quemado_pct": 62, "sev_alta_pct": 30,
    "p0_quemado_pre": 35.7, "p0_quemado_post": 18.9,
    "aumento_garganta_17": aum["garganta_17"], "aumento_garganta_6": aum["garganta_6"],
    "aumento_navaluenga": aum["navaluenga"],
    "pd_t100": t100["Pd_mm"], "beta_t100": t100["beta"]["central"], "tc_h": norma["tc_h"],
    "q100_pre": t100["Q_m3s"]["central"]["pre"], "q100_post": t100["Q_m3s"]["central"]["post"],
}
cuenca_geo = json.loads((SALIDA / "cuenca_piloto.geojson").read_text(encoding="utf-8"))
cauces_geo = json.loads((SALIDA / "cauces.geojson").read_text(encoding="utf-8"))
pueblos_geo = json.loads((SALIDA / "pueblos.geojson").read_text(encoding="utf-8"))
js = ("// Generado por qgis/06_exportar_visor.py — no editar a mano\n"
      f"const LIMITES = {json.dumps(capas)};\n"
      f"const RESUMEN = {json.dumps(resumen)};\n"
      f"const CUENCA = {json.dumps(cuenca_geo)};\n"
      f"const CAUCES = {json.dumps(cauces_geo)};\n"
      f"const PUEBLOS = {json.dumps(pueblos_geo, ensure_ascii=False)};\n")
(SALIDA / "capas.js").write_text(js, encoding="utf-8")
print("Capas:", capas)
print("Pueblos:", [p["properties"]["nombre"] for p in pueblos])
print("Tamaños (KB):", {p.name: round(p.stat().st_size / 1024) for p in SALIDA.iterdir()})
