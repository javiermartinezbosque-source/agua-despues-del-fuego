# -*- coding: utf-8 -*-
"""
FASE 4 — UMBRAL DE ESCORRENTÍA P0 (NORMA 5.2-IC), ANTES Y DESPUÉS DEL INCENDIO
Escrito para QGIS 3.44 (usa solo GDAL y numpy). Requiere la fase 2 y la 3.

El umbral de escorrentía P0 (mm) es la lluvia que el suelo absorbe antes de
que empiece a escurrir el agua: cuanto MÁS BAJO, más escorrentía genera.
Norma 5.2-IC Drenaje superficial (Orden FOM/298/2016), tabla 2.3 (valor
inicial P0i según uso del suelo, pendiente y grupo hidrológico de suelo),
con la actualización de la Resolución de 26/03/2018 (BOE-A-2018-7489).

Fuentes de datos (se leen por internet, solo la ventana de la zona):
  - Cobertura del suelo: ESA WorldCover 2021 (10 m), anterior al incendio.
    La tabla 2.3 usa códigos Corine Land Cover; cada clase de WorldCover se
    asigna al código Corine equivalente (ver USO_A_CORINE).
  - Textura del suelo: SoilGrids 2.0 (ISRIC, 250 m), arena/limo/arcilla de
    0 a 30 cm. Con la textura USDA se asigna el grupo hidrológico según la
    tabla 2.4 de la norma.
    ⚠️ La norma pide usar el mapa de su figura 2.7, que no está publicado
       como capa SIG. SoilGrids solo mira la textura: no capta la poca
       profundidad de los suelos sobre granito en laderas fuertes (que los
       llevaría al grupo D). Es la mayor incertidumbre de esta capa.

Escenario después del incendio:
  La tabla 2.3 incluye el uso 33400 "Zonas quemadas" (A 15, B 8, C 6, D 4).
  Se interpola entre el P0 original y el de zona quemada según la severidad:
      P0_post = P0_pre − f · (P0_pre − P0_quemado)
      f = 0 (no quemado), 0,25 (baja), 0,5 (moderada-baja),
          0,75 (moderada-alta), 1 (alta)
  ⚠️ Los valores de f son un criterio propio (la norma no gradúa por
     severidad): conviene contrastarlos con bibliografía post-incendio.

No se aplica el coeficiente corrector regional β (P0 = P0i · β): multiplica
toda la zona por el mismo valor y no cambia la comparación entre píxeles ni
entre escenarios. Habrá que aplicarlo si se calculan caudales.

Resultados en resultados/fase4/.
"""

from pathlib import Path

import numpy as np
from osgeo import gdal
gdal.UseExceptions()

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
FASE2, FASE3 = P / "resultados" / "fase2", P / "resultados" / "fase3"
SALIDA = P / "resultados" / "fase4"
SEVERIDAD = P / "datos" / "incendio" / "tietar_severidad_20m.tif"
WORLDCOVER = ("/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/"
              "v200/2021/map/ESA_WorldCover_10m_2021_v200_N39W006_Map.tif")
SOILGRIDS = "/vsicurl/https://files.isric.org/soilgrids/latest/data/{var}/{var}_{prof}_mean.vrt"
PROFUNDIDADES = {"0-5cm": 5, "5-15cm": 10, "15-30cm": 15}   # espesor de cada capa (cm)

# Tabla 2.3 (mm) — columnas A, B, C, D. Para los usos con distinción por
# pendiente: (valores con pendiente ≥ 3 %, valores con pendiente < 3 %).
TABLA_23 = {
    "11200 Tejido urbano discontinuo":        [(24, 14, 8, 6)],
    "21100 Tierras de labor en secano (2018)": [(62, 28, 15, 10), (75, 34, 19, 14)],
    "31100 Frondosas / 31200 Coníferas":       [(90, 47, 31, 23)],
    "32100 Pastizales naturales":              [(53, 23, 14, 9), (80, 35, 17, 10)],
    "32311 Matorral denso o medianamente denso": [(75, 34, 22, 16)],
    "33300 Espacios con vegetación escasa":    [(24, 14, 8, 6), (58, 25, 12, 7)],
    "41100 Humedales":                         [(2, 2, 2, 2)],
    "51100 Cursos y láminas de agua":          [(0, 0, 0, 0)],
}
P0_QUEMADO = (15, 8, 6, 4)          # 33400 Zonas quemadas
F_SEVERIDAD = {0: 0.0, 1: 0.25, 2: 0.5, 3: 0.75, 4: 1.0}

# Clases de ESA WorldCover -> uso de la tabla 2.3
USO_A_CORINE = {
    10: "31100 Frondosas / 31200 Coníferas",          # cubierta arbórea
    20: "32311 Matorral denso o medianamente denso",  # matorral
    30: "32100 Pastizales naturales",                 # herbáceas
    40: "21100 Tierras de labor en secano (2018)",    # cultivos
    50: "11200 Tejido urbano discontinuo",            # construido (pueblos)
    60: "33300 Espacios con vegetación escasa",       # suelo desnudo o escaso
    70: "51100 Cursos y láminas de agua",             # nieve (no hay en la zona)
    80: "51100 Cursos y láminas de agua",             # agua
    90: "41100 Humedales",
    95: "41100 Humedales",
    100: "33300 Espacios con vegetación escasa",      # musgos y líquenes
}

SALIDA.mkdir(parents=True, exist_ok=True)
ref = gdal.Open(str(FASE2 / "mdt_10m.tif"))
gt, proj = ref.GetGeoTransform(), ref.GetProjection()
NY, NX = ref.RasterYSize, ref.RasterXSize
LIMITES = (gt[0], gt[3] + gt[5] * NY, gt[0] + gt[1] * NX, gt[3])


def a_la_grilla(origen, metodo):
    """Recorta y remuestrea cualquier ráster a la grilla del MDT de 10 m."""
    return gdal.Warp("", origen, format="MEM", dstSRS="EPSG:25830", outputBounds=LIMITES,
                     xRes=10, yRes=10, resampleAlg=metodo).ReadAsArray()


def guardar(nombre, arr, tipo=gdal.GDT_Float32, nodata=-9999):
    d = gdal.GetDriverByName("GTiff").Create(str(SALIDA / nombre), NX, NY, 1, tipo,
                                             ["COMPRESS=DEFLATE", "TILED=YES"])
    d.SetGeoTransform(gt); d.SetProjection(proj)
    b = d.GetRasterBand(1); b.SetNoDataValue(nodata); b.WriteArray(arr)
    d = None


# ---------------- 1. COBERTURA DEL SUELO ----------------
print("▶ ESA WorldCover 2021 (lectura remota de la ventana)")
cob = a_la_grilla(WORLDCOVER, "near").astype(np.int16)
guardar("cobertura_worldcover.tif", cob, gdal.GDT_Int16, 0)


# ---------------- 2. GRUPO HIDROLÓGICO DE SUELO ----------------
print("▶ SoilGrids: textura media 0-30 cm")
fr = {}
for var in ("sand", "silt", "clay"):
    acum = np.zeros((NY, NX)); peso = 0
    for prof, espesor in PROFUNDIDADES.items():
        acum += a_la_grilla(SOILGRIDS.format(var=var, prof=prof), "bilinear") * espesor
        peso += espesor
    fr[var] = acum / peso / 10          # g/kg -> %
total = fr["sand"] + fr["silt"] + fr["clay"]
total[total == 0] = np.nan
arena, limo, arcilla = (fr[v] / total * 100 for v in ("sand", "silt", "clay"))


def textura_usda(s, si, c):
    """Clase textural USDA (triángulo de texturas)."""
    if si + 1.5 * c < 15: return "arenosa"
    if si + 2 * c < 30: return "arenosa-franca"
    if (7 <= c < 20 and s > 52 and si + 2 * c >= 30) or (c < 7 and si < 50 and si + 2 * c >= 30):
        return "franco-arenosa"
    if 7 <= c < 27 and 28 <= si < 50 and s <= 52: return "franca"
    if (si >= 50 and 12 <= c < 27) or (50 <= si < 80 and c < 12): return "franco-limosa"
    if si >= 80 and c < 12: return "limosa"
    if 20 <= c < 35 and si < 28 and s > 45: return "franco-arcillo-arenosa"
    if 27 <= c < 40 and 20 < s <= 45: return "franco-arcillosa"
    if 27 <= c < 40 and s <= 20: return "franco-arcillo-limosa"
    if c >= 35 and s > 45: return "arcillo-arenosa"
    if c >= 40 and si >= 40: return "arcillo-limosa"
    return "arcillosa"


# Tabla 2.4 de la norma 5.2-IC: textura -> grupo (0=A, 1=B, 2=C, 3=D)
GRUPO = {"arenosa": 0, "arenosa-franca": 0,
         "franco-arenosa": 1, "franca": 1, "franco-arcillo-arenosa": 1, "franco-limosa": 1, "limosa": 1,
         "franco-arcillosa": 2, "franco-arcillo-limosa": 2, "arcillo-arenosa": 2,
         "arcillosa": 3, "arcillo-limosa": 3}
v_textura = np.vectorize(textura_usda, otypes=[object])
# La textura cambia poco: se calcula sobre valores redondeados para ir rápido
clave = np.round(arena).astype(int) * 1000 + np.round(arcilla).astype(int)
grupo = np.full((NY, NX), 1, np.int8)
for k in np.unique(clave[np.isfinite(total)]):
    s, c = k // 1000, k % 1000
    grupo[clave == k] = GRUPO[textura_usda(s, 100 - s - c, c)]
guardar("grupo_hidrologico.tif", grupo, gdal.GDT_Byte, 255)


# ---------------- 3. P0 ANTES DEL INCENDIO ----------------
print("▶ P0 antes del incendio (tabla 2.3)")
pend_pct = np.tan(np.radians(gdal.Open(str(FASE2 / "pendiente.tif")).ReadAsArray())) * 100
llano = pend_pct < 3
p0_pre = np.full((NY, NX), np.nan, np.float32)
for clase, uso in USO_A_CORINE.items():
    filas = TABLA_23[uso]
    for g in range(4):
        m = (cob == clase) & (grupo == g)
        p0_pre[m & ~llano] = filas[0][g]
        p0_pre[m & llano] = filas[-1][g]          # si no distingue pendiente, es el mismo valor
guardar("p0_pre.tif", np.nan_to_num(p0_pre, nan=-9999))


# ---------------- 4. P0 DESPUÉS DEL INCENDIO ----------------
print("▶ P0 después del incendio (interpolado hacia 'Zonas quemadas' según severidad)")
sev = a_la_grilla(str(SEVERIDAD), "near")
f = np.zeros((NY, NX), np.float32)
for s_, valor in F_SEVERIDAD.items():
    f[sev == s_] = valor
p0_q = np.choose(grupo.clip(0, 3), P0_QUEMADO).astype(np.float32)
p0_post = np.where(p0_pre > p0_q, p0_pre - f * (p0_pre - p0_q), p0_pre)
guardar("p0_post.tif", np.nan_to_num(p0_post, nan=-9999))


# ---------------- 5. RESUMEN EN LA CUENCA PILOTO ----------------
piloto = gdal.Open(str(FASE3 / "piloto.tif")).ReadAsArray() == 1
nombres_cob = {10: "Arbolado", 20: "Matorral", 30: "Herbáceas", 40: "Cultivos", 50: "Urbano",
               60: "Suelo desnudo", 80: "Agua", 90: "Humedal"}
lineas = ["UMBRAL DE ESCORRENTÍA P0 (norma 5.2-IC) — cuenca piloto", "",
          "Cobertura (WorldCover 2021):"]
for c_, n in nombres_cob.items():
    pct = (cob[piloto] == c_).mean() * 100
    if pct >= 0.1:
        lineas.append(f"   {n:<14}{pct:5.1f} %")
lineas.append("Grupo hidrológico de suelo (SoilGrids + tabla 2.4):")
for g, n in enumerate("ABCD"):
    lineas.append(f"   Grupo {n}       {(grupo[piloto] == g).mean() * 100:5.1f} %")
quem = np.isin(sev, [1, 2, 3, 4]) & piloto
lineas += ["",
           f"P0 medio en la cuenca:      antes {np.nanmean(p0_pre[piloto]):5.1f} mm   "
           f"después {np.nanmean(p0_post[piloto]):5.1f} mm",
           f"P0 medio en la zona quemada: antes {np.nanmean(p0_pre[quem]):5.1f} mm   "
           f"después {np.nanmean(p0_post[quem]):5.1f} mm",
           f"Reducción media de P0 en la zona quemada: "
           f"{(1 - np.nanmean(p0_post[quem]) / np.nanmean(p0_pre[quem])) * 100:.0f} %"]
texto = "\n".join(lineas)
print("\n" + texto)
(SALIDA / "resumen_p0.txt").write_text(texto, encoding="utf-8")
