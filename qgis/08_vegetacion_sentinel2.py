# -*- coding: utf-8 -*-
"""
FASE 8 — VEGETACIÓN ANTES Y DESPUÉS DEL INCENDIO (Sentinel-2, falso color)
Requiere las fases 2, 3 y 6. Usa solo GDAL y numpy.

Lee directamente del catálogo abierto de Sentinel-2 L2A en AWS (Element 84,
https://registry.opendata.aws/sentinel-2-l2a-cogs/) SOLO el recorte de la
cuenca piloto (+1 km), gracias a que los archivos son COG (/vsicurl).

  Antes:   2026-07-16  (S2A, tesela 30TUK, 0,7 % de nubes)
  Después: 2026-09-14  (S2A, tesela 30TUK, 0 % de nubes)
  Misma órbita y misma hora → la iluminación es comparable.

Falso color infrarrojo (R = B08 infrarrojo cercano, G = B04 rojo, B = B03 verde):
  la vegetación sana refleja mucho infrarrojo → se ve ROJA;
  lo quemado (ceniza, carbón) refleja poco → se ve gris oscuro verdoso;
  el agua absorbe el infrarrojo → se ve negra.
Se usa el MISMO estiramiento de color en las dos fechas, para que la
diferencia de color sea real y no un efecto del contraste.

Resultados:
  datos/sentinel2/s2_{pre,post}_843.tif   (recorte de las bandas, 10 m)
  resultados/fase8/ndvi_{pre,post}.tif, resumen_vegetacion.txt
  visor/datos/vegetacion_{pre,post}.jpg y visor/datos/vegetacion.js
Uso: .\\ejecutar_sin_qgis.bat 08_vegetacion_sentinel2.py
"""
import json
from pathlib import Path

import numpy as np
from osgeo import gdal, osr
gdal.UseExceptions()
gdal.SetConfigOption("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")   # lectura remota más rápida
gdal.SetConfigOption("AWS_NO_SIGN_REQUEST", "YES")

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3 = P / "resultados" / "fase2", P / "resultados" / "fase3"
F8 = P / "resultados" / "fase8"
S2 = P / "datos" / "sentinel2"
VISOR = P / "visor" / "datos"
BASE = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/30/T/UK/2026"
ESCENAS = {
    "pre": (f"{BASE}/7/S2A_30TUK_20260716_1_L2A", "2026-07-16"),
    "post": (f"{BASE}/9/S2A_30TUK_20260914_1_L2A", "2026-09-14"),
}
BANDAS = ("B08", "B04", "B03")          # falso color: infrarrojo, rojo, verde
# Reflectancia = DN·1e-4. Ojo: los metadatos del catálogo indican un desplazamiento de −0,1
# (baseline ≥ 04.00), pero en estos COG ya viene aplicado: hay muchos DN < 1000 en zonas
# oscuras, que darían reflectancias negativas. Por eso aquí el desplazamiento es 0.
ESCALA, DESPLAZAMIENTO = 1e-4, 0.0
UMBRAL_PERDIDA = 0.2                     # caída de NDVI que consideramos "pérdida de vegetación"

for d in (F8, S2):
    d.mkdir(parents=True, exist_ok=True)
leer = lambda p: gdal.Open(str(p)).ReadAsArray()
ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
piloto = leer(F3 / "piloto.tif") == 1

# Mismo recorte que el visor (fase 6): la cuenca piloto con 1 km de margen
filas, cols = np.where(piloto)
m = 100
f0, f1 = max(filas.min() - m, 0), min(filas.max() + m, ref.RasterYSize)
c0, c1 = max(cols.min() - m, 0), min(cols.max() + m, ref.RasterXSize)
LIM = (gt[0] + c0 * 10, gt[3] - f1 * 10, gt[0] + c1 * 10, gt[3] - f0 * 10)
pil = piloto[f0:f1, c0:c1]

# ---------------- 1. LEER LAS BANDAS (solo el recorte) ----------------
refl = {}
for esc, (url, fecha) in ESCENAS.items():
    destino = S2 / f"s2_{esc}_843.tif"
    if not destino.exists():
        print(f"Leyendo {esc} ({fecha}) de AWS…")
        vrt = gdal.BuildVRT("", [f"/vsicurl/{url}/{b}.tif" for b in BANDAS], separate=True)
        gdal.Warp(str(destino), vrt, dstSRS="EPSG:25830", outputBounds=LIM, xRes=10, yRes=10,
                  resampleAlg="bilinear", creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
    dn = leer(destino).astype(np.float32)
    refl[esc] = np.clip(dn * ESCALA + DESPLAZAMIENTO, 0, 1)        # (3, filas, cols): NIR, rojo, verde

# ---------------- 2. NDVI Y PÉRDIDA DE VEGETACIÓN ----------------
ndvi = {}
for esc, r in refl.items():
    nir, rojo = r[0], r[1]
    ndvi[esc] = (nir - rojo) / np.maximum(nir + rojo, 1e-6)
    mem = gdal.GetDriverByName("GTiff").Create(str(F8 / f"ndvi_{esc}.tif"), ndvi[esc].shape[1],
                                               ndvi[esc].shape[0], 1, gdal.GDT_Float32,
                                               options=["COMPRESS=DEFLATE"])
    mem.SetGeoTransform((LIM[0], 10, 0, LIM[3], 0, -10)); mem.SetProjection(ref.GetProjection())
    mem.GetRasterBand(1).WriteArray(ndvi[esc]); mem = None

dif = ndvi["post"] - ndvi["pre"]
sev = gdal.Warp("", str(P / "datos" / "incendio" / "tietar_severidad_20m.tif"), format="MEM",
                outputBounds=LIM, xRes=10, yRes=10, resampleAlg="near").ReadAsArray()
quemado = pil & (sev >= 1) & (sev <= 4)
perdida = pil & (dif <= -UMBRAL_PERDIDA)
lineas = [
    "VEGETACIÓN ANTES Y DESPUÉS DEL INCENDIO — cuenca piloto",
    f"Antes: {ESCENAS['pre'][1]} · Después: {ESCENAS['post'][1]} (Sentinel-2 L2A, tesela 30TUK)",
    f"NDVI medio de la cuenca: {ndvi['pre'][pil].mean():.2f} → {ndvi['post'][pil].mean():.2f}",
    f"NDVI medio en lo quemado: {ndvi['pre'][quemado].mean():.2f} → {ndvi['post'][quemado].mean():.2f}",
    f"Superficie con caída de NDVI ≥ {UMBRAL_PERDIDA}: {perdida.sum() / 1e4:.1f} km² "
    f"({perdida.sum() / pil.sum() * 100:.0f} % de la cuenca)",
    "NDVI medio por clase de severidad (antes → después):",
]
for s_, nombre in ((0, "sin quemar"), (1, "baja"), (2, "moderada-baja"), (3, "moderada-alta"), (4, "alta")):
    sel = pil & (sev == s_)
    if sel.any():
        lineas.append(f"  {nombre:14s} {ndvi['pre'][sel].mean():.2f} → {ndvi['post'][sel].mean():.2f}"
                      f"  ({sel.sum() / 1e4:.1f} km²)")
(F8 / "resumen_vegetacion.txt").write_text("\n".join(lineas), encoding="utf-8")
print("\n".join(lineas))

# ---------------- 3. PNG EN FALSO COLOR PARA EL VISOR ----------------
# Estiramiento común a las dos fechas: percentiles 2 y 98 de cada banda
lim_banda = [np.percentile(np.concatenate([refl[e][b].ravel() for e in refl]), (2, 98)) for b in range(3)]
GAMMA = 0.85
utm_ = osr.SpatialReference(); utm_.ImportFromEPSG(25830); utm_.SetAxisMappingStrategy(0)
merc_ = osr.SpatialReference(); merc_.ImportFromEPSG(3857); merc_.SetAxisMappingStrategy(0)


def png(nombre, rgba):
    h, w = rgba.shape[1:]
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 4, gdal.GDT_Byte)
    mem.SetGeoTransform((LIM[0], 10, 0, LIM[3], 0, -10)); mem.SetProjection(ref.GetProjection())
    for i in range(4):
        mem.GetRasterBand(i + 1).WriteArray(rgba[i])
    mem.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
    # Al pasar a Web Mercator el rectángulo gira un poco y quedarían bordes negros:
    # se recorta al rectángulo interior que tiene datos en las cuatro esquinas
    t_ = osr.CoordinateTransformation(utm_, merc_)
    esq = [t_.TransformPoint(x, y)[:2] for x, y in ((LIM[0], LIM[1]), (LIM[0], LIM[3]),
                                                     (LIM[2], LIM[1]), (LIM[2], LIM[3]))]
    interior = (max(esq[0][0], esq[1][0]) + 20, max(esq[0][1], esq[2][1]) + 20,
                min(esq[2][0], esq[3][0]) - 20, min(esq[1][1], esq[3][1]) - 20)
    merc = gdal.Warp("", mem, format="MEM", dstSRS="EPSG:3857", outputBounds=interior,
                     xRes=10, yRes=10, resampleAlg="bilinear")
    # JPEG: es una imagen de satélite sin transparencias y así pesa ~5 veces menos que en PNG
    gdal.Translate(str(VISOR / f"{nombre}.jpg"), merc, format="JPEG", bandList=[1, 2, 3],
                   creationOptions=["QUALITY=85"])
    g = merc.GetGeoTransform()
    a = osr.SpatialReference(); a.ImportFromEPSG(3857); a.SetAxisMappingStrategy(0)
    b = osr.SpatialReference(); b.ImportFromEPSG(4326); b.SetAxisMappingStrategy(0)
    t = osr.CoordinateTransformation(a, b)
    o, s, _ = t.TransformPoint(g[0], g[3] + g[5] * merc.RasterYSize)
    e, n, _ = t.TransformPoint(g[0] + g[1] * merc.RasterXSize, g[3])
    return [[round(s, 6), round(o, 6)], [round(n, 6), round(e, 6)]]


limites = {}
for esc, r in refl.items():
    rgba = np.zeros((4,) + r.shape[1:], np.uint8)
    for b in range(3):
        lo, hi = lim_banda[b]
        rgba[b] = (np.clip((r[b] - lo) / (hi - lo), 0, 1) ** GAMMA * 255).astype(np.uint8)
    rgba[3] = 255
    limites[esc] = png(f"vegetacion_{esc}", rgba)
for f in VISOR.glob("*.aux.xml"):
    f.unlink()

resumen = {"fecha_pre": ESCENAS["pre"][1], "fecha_post": ESCENAS["post"][1],
           "ndvi_quemado_pre": round(float(ndvi["pre"][quemado].mean()), 2),
           "ndvi_quemado_post": round(float(ndvi["post"][quemado].mean()), 2),
           "perdida_km2": round(float(perdida.sum() / 1e4), 1),
           "perdida_pct": round(float(perdida.sum() / pil.sum() * 100))}
(VISOR / "vegetacion.js").write_text(
    "// Generado por qgis/08_vegetacion_sentinel2.py — no editar a mano\n"
    f"const VEGETACION = {json.dumps({'limites': limites, **resumen})};\n", encoding="utf-8")
for f in VISOR.glob("vegetacion_*.png"):
    f.unlink()
print("Imágenes:", {p.name: f"{p.stat().st_size / 1e6:.1f} MB" for p in VISOR.glob('vegetacion_*.jpg')})
