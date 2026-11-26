# -*- coding: utf-8 -*-
"""
FASE 9 — DÓNDE ACTUAR PRIMERO: PRIORIZACIÓN POST-INCENDIO POR SUBCUENCAS
Requiere las fases 2 a 5 y 7 (usa la misma red de flujo D8). GDAL, numpy y scipy.

Pregunta: con recursos limitados y antes de las lluvias de otoño, ¿en qué
subcuencas conviene actuar primero (acolchado de laderas, barreras, limpieza de
cauces y obras de drenaje)? Sigue la lógica de las evaluaciones de emergencia
post-incendio (p. ej. los equipos BAER de EE. UU.): PELIGRO × VALORES EN RIESGO.

1. PELIGRO de cada subcuenca (lo que cambia con el incendio):
   · ΔV: volumen de escorrentía EXTRA que genera con la tormenta de proyecto de
     100 años (fase 4b): Σ (C_post − C_pre) · lluvia · área.
   · Laderas vulnerables: superficie quemada con severidad moderada-alta o alta y
     pendiente ≥ 15°, la que más sedimento y arrastres puede aportar.
2. VALORES EN RIESGO (edificios del Catastro, INSPIRE; vías de OpenStreetMap):
   · edificios en zona de susceptibilidad alta o muy alta (fase 5, escenario post);
   · tramos de carretera o calle en esa zona;
   · cruces de vías con cauces (puentes, alcantarillas, badenes), que se pueden
     obstruir con sedimento y restos quemados.
   Cada elemento se une al cauce que lo afectaría y se reparte entre las
   subcuencas según cuánta escorrentía EXTRA le llega de cada una (acumulando
   ΔC por la red de flujo). Así, una garganta quemada que desemboca en un pueblo
   suma ese pueblo; una ladera que no tiene nada aguas abajo suma poco.
3. PRIORIDAD = √(peligro · exposición), las dos normalizadas de 0 a 1 (la exposición
   en escala logarítmica), en 4 clases.
4. Dentro de las subcuencas de prioridad alta o muy alta se marcan las LADERAS A
   PROTEGER, y en toda la cuenca los CRUCES A REVISAR, ordenados por el aumento de
   escorrentía que reciben.

Resultados: resultados/fase9/ y visor/datos/prioridad.js (+ tratamiento.png)
Uso: .\\ejecutar_sin_qgis.bat 09_priorizacion.py
⚠️ Orientativo. Una priorización real requiere visita de campo y los datos de
   la administración (inventario de obras de drenaje, captaciones, etc.).
"""
import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from scipy import ndimage
from osgeo import gdal, ogr, osr
gdal.UseExceptions(); ogr.UseExceptions()

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3, F4, F5 = (P / "resultados" / f for f in ("fase2", "fase3", "fase4", "fase5"))
SALIDA = P / "resultados" / "fase9"
VISOR = P / "visor" / "datos"
OSM = P / "datos" / "osm" / "osm_piloto.json"
OVERPASS = "https://overpass-api.de/api/interpreter"
# Edificios del Catastro (descarga ATOM INSPIRE por municipio): Burgohondo y Navaluenga,
# los dos términos municipales que cubren la cuenca piloto.
CATASTRO = {"05041": "BURGOHONDO", "05163": "NAVALUENGA"}
CATASTRO_DIR = P / "datos" / "catastro"
CATASTRO_URL = "https://www.catastro.hacienda.gob.es/INSPIRE/Buildings/05/{c}-{n}/A.ES.SDGC.BU.{c}.zip"

UMBRAL_CAUCE_KM2 = 0.25          # igual que la fase 7
PEND_LADERA = 15                 # grados: laderas quemadas a proteger
SEV_LADERA = 3                   # severidad ≥ moderada-alta
CLASE_EXPUESTA = 4               # susceptibilidad alta o muy alta (escenario post)
# Peso de cada elemento expuesto (editable)
PESO = {"edificio": 1.0, "via_100m": 1.0, "cruce_carretera": 3.0, "cruce_pista": 1.0}
CARRETERAS = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
              "residential", "living_street", "service"}
PISTAS = {"track"}
PESO_PELIGRO = {"dv": 0.6, "laderas": 0.4}
CLASES_PRIORIDAD = [(0.25, "Baja"), (0.45, "Media"), (0.65, "Alta"), (9, "Muy alta")]
MOV = {1: (-1, 1), 2: (-1, 0), 3: (-1, -1), 4: (0, -1), 5: (1, -1), 6: (1, 0), 7: (1, 1), 8: (0, 1)}

SALIDA.mkdir(parents=True, exist_ok=True)
leer = lambda p: gdal.Open(str(p)).ReadAsArray()
ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform(); proj = ref.GetProjection()
H, W = ref.RasterYSize, ref.RasterXSize
piloto = leer(F3 / "piloto.tif") == 1
sub = leer(F2 / "subcuencas.tif")
direc = np.abs(leer(F2 / "direccion.tif")).astype(np.int16)
pend = leer(F2 / "pendiente.tif").astype(np.float32)
acc_km2 = np.abs(leer(F2 / "acumulacion.tif")) * 100 / 1e6
clase_post = leer(F5 / "clase_post.tif")
c_pre = leer(F5 / "coef_escorrentia_pre.tif").astype(np.float32)
c_post = leer(F5 / "coef_escorrentia_post.tif").astype(np.float32)
sev = gdal.Warp("", str(P / "datos" / "incendio" / "tietar_severidad_20m.tif"), format="MEM",
                outputBounds=(gt[0], gt[3] + gt[5] * H, gt[0] + gt[1] * W, gt[3]),
                xRes=10, yRes=10, resampleAlg="near").ReadAsArray()
norma = json.loads((F4 / "parametros_norma.json").read_text(encoding="utf-8"))
t100 = norma["T"]["100"]
LLUVIA_MM = t100["I_mmh"] * norma["tc_h"]          # lluvia de la tormenta de proyecto (≈ 91 mm)

srs = osr.SpatialReference(); srs.ImportFromEPSG(25830); srs.SetAxisMappingStrategy(0)
wgs = osr.SpatialReference(); wgs.ImportFromEPSG(4326); wgs.SetAxisMappingStrategy(0)
a_wgs = osr.CoordinateTransformation(srs, wgs)
a_utm = osr.CoordinateTransformation(wgs, srs)


# ---------------- 1. OPENSTREETMAP ----------------
filas, cols = np.where(piloto)
x0, x1 = gt[0] + (cols.min() - 30) * 10, gt[0] + (cols.max() + 30) * 10
y0, y1 = gt[3] - (filas.max() + 30) * 10, gt[3] - (filas.min() - 30) * 10
if not OSM.exists():
    OSM.parent.mkdir(parents=True, exist_ok=True)
    o, s, _ = a_wgs.TransformPoint(x0, y0); e, n, _ = a_wgs.TransformPoint(x1, y1)
    bbox = f"{s:.5f},{o:.5f},{n:.5f},{e:.5f}"
    consulta = f"""[out:json][timeout:120];
(way["highway"~"^({'|'.join(sorted(CARRETERAS | PISTAS))})$"]({bbox}););
out tags geom;"""
    print("▶ Descargando OpenStreetMap (Overpass)…")
    pet = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({"data": consulta}).encode(),
                                 headers={"User-Agent": "proyecto-educativo-sig/1.0"})
    with urllib.request.urlopen(pet, timeout=180) as r:
        OSM.write_bytes(r.read())
osm = json.loads(OSM.read_text(encoding="utf-8"))["elements"]


def a_celda(lon, lat):
    x, y, _ = a_utm.TransformPoint(lon, lat)
    return int((gt[3] - y) / 10), int((x - gt[0]) / 10)


edificios, via = [], np.zeros((H, W), np.uint8)    # via: 1 pista, 2 carretera/calle
for el in osm:
    g = el.get("geometry")
    if not g:
        continue
    if "highway" in el["tags"]:
        tipo = 2 if el["tags"]["highway"] in CARRETERAS else 1
        pts = [a_utm.TransformPoint(p["lon"], p["lat"])[:2] for p in g]
        for (xa, ya), (xb, yb) in zip(pts[:-1], pts[1:]):
            n = max(int(np.hypot(xb - xa, yb - ya) / 4), 1)       # un punto cada 4 m
            xs, ys = np.linspace(xa, xb, n + 1), np.linspace(ya, yb, n + 1)
            ff, cc = ((gt[3] - ys) / 10).astype(int), ((xs - gt[0]) / 10).astype(int)
            ok = (ff >= 0) & (ff < H) & (cc >= 0) & (cc < W)
            via[ff[ok], cc[ok]] = np.maximum(via[ff[ok], cc[ok]], tipo)

CATASTRO_DIR.mkdir(parents=True, exist_ok=True)
for cod, nombre in CATASTRO.items():
    z = CATASTRO_DIR / f"{cod}.zip"
    if not z.exists():
        print(f"▶ Descargando edificios del Catastro: {nombre}")
        url = CATASTRO_URL.format(c=cod, n=nombre).replace(" ", "%20")
        with urllib.request.urlopen(url, timeout=300) as r:
            z.write_bytes(r.read())
    gml = [f for f in gdal.ReadDir(f"/vsizip/{z}") if f.endswith("building.gml")][0]
    ds_cat = ogr.Open(f"/vsizip/{z}/{gml}")                       # ya viene en EPSG:25830
    for f in ds_cat.GetLayer(0):
        g = f.GetGeometryRef()
        if g is not None:
            c = g.Centroid()
            fi_, ci_ = int((gt[3] - c.GetY()) / 10), int((c.GetX() - gt[0]) / 10)
            if 0 <= fi_ < H and 0 <= ci_ < W and piloto[fi_, ci_]:
                edificios.append((fi_, ci_))
print(f"Catastro: {len(edificios)} edificios en la cuenca · OSM: {(via > 0).sum() * 10 / 1000:.0f} km de vías (aprox.)")


# ---------------- 2. RED DE FLUJO D8 Y CONTRIBUCIÓN DE CADA SUBCUENCA ----------------
idx = np.flatnonzero(piloto); N = idx.size
pos = -np.ones(H * W, np.int64); pos[idx] = np.arange(N)
fi, ci = np.divmod(idx, W)
d = direc.ravel()[idx]
df = np.array([MOV.get(k, (0, 0))[0] for k in range(9)])[np.clip(d, 0, 8)]
dc = np.array([MOV.get(k, (0, 0))[1] for k in range(9)])[np.clip(d, 0, 8)]
f2, c2 = fi + df, ci + dc
ok = (d >= 1) & (d <= 8) & (f2 >= 0) & (f2 < H) & (c2 >= 0) & (c2 < W)
sig = np.full(N, -1, np.int64); sig[ok] = pos[f2[ok] * W + c2[ok]]
es_cauce = acc_km2.ravel()[idx] >= UMBRAL_CAUCE_KM2

# Profundidad = pasos hasta salir del piloto (para recorrer la red de arriba abajo)
prof = np.zeros(N, np.int64); tiene = sig >= 0
for _ in range(20000):
    nueva = np.where(tiene, prof[np.maximum(sig, 0)] + 1, 0)
    if np.array_equal(nueva, prof):
        break
    prof = nueva

ids = np.unique(sub.ravel()[idx]); K = len(ids)
col_sub = np.searchsorted(ids, sub.ravel()[idx])
dC = np.clip(c_post.ravel()[idx] - c_pre.ravel()[idx], 0, None) * 100 / 1e6   # km² efectivos extra por celda
contrib = np.zeros((N, K), np.float32)
contrib[np.arange(N), col_sub] = dC
orden = np.argsort(-prof, kind="stable")
cortes = np.flatnonzero(np.diff(prof[orden])) + 1
for grupo in np.split(orden, cortes):          # de la cabecera a la salida
    g = grupo[sig[grupo] >= 0]
    if g.size:
        np.add.at(contrib, sig[g], contrib[g])


def receptor(celdas):
    """Para cada celda, el primer punto de cauce que encuentra bajando."""
    r = celdas.copy()
    for _ in range(400):
        mover = (~es_cauce[r]) & (sig[r] >= 0)
        if not mover.any():
            break
        r[mover] = sig[r[mover]]
    return r


# ---------------- 3. ELEMENTOS EXPUESTOS ----------------
elementos = []          # (tipo, peso, índice en la red, fila, col, descripción)
expuesta = piloto & (clase_post >= CLASE_EXPUESTA)
for f, c in edificios:
    if expuesta[f, c]:
        elementos.append(("edificio", PESO["edificio"], pos[f * W + c], f, c))
via_exp = (via == 2) & expuesta
for f, c in zip(*np.where(via_exp)):
    elementos.append(("via_100m", PESO["via_100m"] / 10, pos[f * W + c], f, c))  # cada celda = 10 m
# Cruces de vías con cauces: grupos de celdas vía ∧ cauce
cruce = (via > 0) & piloto & (acc_km2 >= UMBRAL_CAUCE_KM2)
etq, n_cruces = ndimage.label(cruce, structure=np.ones((3, 3)))
cruces = []
for k in range(1, n_cruces + 1):
    ff, cc = np.where(etq == k)
    j = np.argmax(acc_km2[ff, cc]); f, c = ff[j], cc[j]
    tipo = "cruce_carretera" if (via[ff, cc] == 2).any() else "cruce_pista"
    elementos.append((tipo, PESO[tipo], pos[f * W + c], f, c))
    cruces.append((f, c, tipo))

e_tipo = np.array([e[0] for e in elementos]); e_peso = np.array([e[1] for e in elementos])
e_rec = receptor(np.array([e[2] for e in elementos]))
reparto = contrib[e_rec]                              # km² extra que llegan de cada subcuenca
total = reparto.sum(1, keepdims=True)
cuota = np.divide(reparto, total, out=np.zeros_like(reparto), where=total > 1e-9)
exposicion = (e_peso[:, None] * cuota).sum(0)         # por subcuenca


# ---------------- 4. PELIGRO Y PRIORIDAD ----------------
filas_tabla = []
celdas_sub = sub.ravel()[idx]
pend_v, sev_v = pend.ravel()[idx], sev.ravel()[idx]
for k, s_id in enumerate(ids):
    m = celdas_sub == s_id
    area = m.sum() * 100 / 1e6
    dv = dC[m].sum() * 1e6 * LLUVIA_MM / 1000                          # m³ extra
    lad = (m & (sev_v >= SEV_LADERA) & (pend_v >= PEND_LADERA)).sum() * 100 / 1e6
    quem = (m & (sev_v >= 1)).sum() * 100 / 1e6
    filas_tabla.append(dict(id=int(s_id), area_km2=float(area), quemado_pct=float(quem / area * 100),
                            dv_m3=float(dv), laderas_km2=float(lad), exposicion=float(exposicion[k])))
dv_max = max(t["dv_m3"] for t in filas_tabla); lad_max = max(t["laderas_km2"] for t in filas_tabla)
ex_max = max(t["exposicion"] for t in filas_tabla)
for t in filas_tabla:
    t["peligro"] = PESO_PELIGRO["dv"] * t["dv_m3"] / dv_max + PESO_PELIGRO["laderas"] * t["laderas_km2"] / lad_max
pe_max = max(t["peligro"] for t in filas_tabla)
for t in filas_tabla:
    t["peligro"] /= pe_max
    # Escala logarítmica: pasar de 0 a 5 elementos expuestos pesa más que pasar de 50 a 55
    t["exposicion_n"] = float(np.log1p(t["exposicion"]) / np.log1p(ex_max))
    t["indice"] = float(np.sqrt(t["peligro"] * t["exposicion_n"]))
    t["prioridad"] = next(n for lim, n in CLASES_PRIORIDAD if t["indice"] < lim)
filas_tabla.sort(key=lambda t: -t["indice"])
for i, t in enumerate(filas_tabla, 1):
    t["puesto"] = i

# Qué hay aguas abajo de cada subcuenca (para el texto del visor)
for t in filas_tabla:
    k = int(np.searchsorted(ids, t["id"]))
    peso_tipo = {}
    for tipo in PESO:
        sel = e_tipo == tipo
        peso_tipo[tipo] = float(cuota[sel, k].sum())            # elementos (o celdas de 10 m de vía)
    t["edificios_eq"] = round(peso_tipo["edificio"], 1)
    t["via_m_eq"] = round(peso_tipo["via_100m"] * 10)
    t["cruces_eq"] = round(peso_tipo["cruce_carretera"] + peso_tipo["cruce_pista"], 1)
    # Edificios y cruces DENTRO de la subcuenca, en zona expuesta (más fácil de contar)
    t["edificios_dentro"] = int(sum(1 for e in elementos if e[0] == "edificio" and sub[e[3], e[4]] == t["id"]))
    t["cruces_dentro"] = int(sum(1 for f, c, _ in cruces if sub[f, c] == t["id"]))

# Referencia de ubicación: pueblo más cercano a la desembocadura de cada subcuenca
import csv
pueblos = []
with open(P / "datos" / "pueblos_0556.csv", encoding="utf-8") as fh:
    for r in csv.DictReader(fh):
        if r["tipo"] == "village":
            pueblos.append((r["nombre"], float(r["x_25830"]), float(r["y_25830"])))
RUMBOS = ["este", "noreste", "norte", "noroeste", "oeste", "suroeste", "sur", "sureste"]
for t in filas_tabla:
    m = piloto & (sub == t["id"])
    ff, cc = np.where(m)
    j = np.argmax(acc_km2[ff, cc])
    xd, yd = gt[0] + (cc[j] + 0.5) * 10, gt[3] - (ff[j] + 0.5) * 10
    xm, ym = gt[0] + (cc.mean() + 0.5) * 10, gt[3] - (ff.mean() + 0.5) * 10
    nombre, xp, yp = min(pueblos, key=lambda p: np.hypot(p[1] - xd, p[2] - yd))
    ang = np.degrees(np.arctan2(ym - yp, xm - xp)) % 360
    t["referencia"] = f"{RUMBOS[int((ang + 22.5) // 45) % 8]} de {nombre}"
    t["dist_pueblo_km"] = round(float(np.hypot(xm - xp, ym - yp)) / 1000, 1)

# ---------------- 5. LADERAS A PROTEGER Y CRUCES A REVISAR ----------------
prioritarias = [t["id"] for t in filas_tabla if t["prioridad"] in ("Alta", "Muy alta")]
laderas = piloto & np.isin(sub, prioritarias) & (sev >= SEV_LADERA) & (pend >= PEND_LADERA)
dA = contrib.sum(1)                                   # km² extra que llegan a cada celda de la red
e_pre = np.abs(leer(F5 / "escorrentia_aportada_pre.tif"))      # km² efectivos (×100/1e6), fase 5
e_post = np.abs(leer(F5 / "escorrentia_aportada_post.tif"))
lista_cruces = []
for f, c, tipo in cruces:
    r = receptor(np.array([pos[f * W + c]]))[0]
    v = (slice(max(f - 1, 0), f + 2), slice(max(c - 1, 0), c + 2))          # ventana 3×3
    k3 = np.unravel_index(np.argmax(e_pre[v]), e_pre[v].shape)
    a, b = e_pre[v][k3], e_post[v][k3]
    lista_cruces.append(dict(fila=int(f), col=int(c), tipo=tipo, aumento_km2=float(dA[r]),
                             m3_extra=round(float(dA[r]) * 1e6 * LLUVIA_MM / 1000, -2),
                             aumento_pct=round(float((b / a - 1) * 100)) if a > 0 else None,
                             cuenca_km2=round(float(acc_km2[f, c]), 1), subcuenca=int(sub[f, c])))
lista_cruces.sort(key=lambda x: -x["aumento_km2"])


# ---------------- 6. GUARDAR ----------------
def guardar(nombre, arr, tipo=gdal.GDT_Byte, nodata=0):
    ds = gdal.GetDriverByName("GTiff").Create(str(SALIDA / nombre), W, H, 1, tipo, ["COMPRESS=DEFLATE"])
    ds.SetGeoTransform(gt); ds.SetProjection(proj)
    b = ds.GetRasterBand(1); b.SetNoDataValue(nodata); b.WriteArray(arr); ds = None


clase_num = {"Baja": 1, "Media": 2, "Alta": 3, "Muy alta": 4}
mapa_prio = np.zeros((H, W), np.uint8)
for t in filas_tabla:
    mapa_prio[piloto & (sub == t["id"])] = clase_num[t["prioridad"]]
guardar("prioridad_subcuencas.tif", mapa_prio)
guardar("laderas_a_proteger.tif", laderas.astype(np.uint8))

# Polígonos de subcuencas (recortadas al piloto) en GeoJSON 4326
mem = gdal.GetDriverByName("MEM").Create("", W, H, 1, gdal.GDT_Int32)
mem.SetGeoTransform(gt); mem.SetProjection(proj)
mem.GetRasterBand(1).WriteArray(np.where(piloto, sub, 0).astype(np.int32))
vds = ogr.GetDriverByName("MEM").CreateDataSource("")
capa = vds.CreateLayer("sub", srs, ogr.wkbPolygon); capa.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
gdal.Polygonize(mem.GetRasterBand(1), mem.GetRasterBand(1), capa, 0)
por_id = {t["id"]: t for t in filas_tabla}
geoms = {}
for f in capa:
    i = f.GetField("id")
    if i in por_id:
        g = f.GetGeometryRef().Clone()
        geoms[i] = g if i not in geoms else geoms[i].Union(g)
ct = osr.CoordinateTransformation(srs, wgs)
feats = []
for i, g in geoms.items():
    g = g.SimplifyPreserveTopology(12); g.Transform(ct)
    props = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in por_id[i].items()}
    feats.append({"type": "Feature", "geometry": json.loads(g.ExportToJson()), "properties": props})


def lonlat(f, c):
    lon, lat, _ = a_wgs.TransformPoint(gt[0] + (c + 0.5) * 10, gt[3] - (f + 0.5) * 10)
    return [round(lon, 5), round(lat, 5)]


top_cruces = [dict(x, coords=lonlat(x["fila"], x["col"]), puesto=i + 1)
              for i, x in enumerate(lista_cruces[:10])]
for x in top_cruces:
    x.pop("fila"); x.pop("col")

# Imagen de laderas a proteger para el visor (mismo recorte y método que la fase 6)
m = 100
f0, f1 = max(filas.min() - m, 0), min(filas.max() + m, H)
c0, c1 = max(cols.min() - m, 0), min(cols.max() + m, W)
rgba = np.zeros((4, f1 - f0, c1 - c0), np.uint8)
sel = laderas[f0:f1, c0:c1]
rgba[0][sel], rgba[1][sel], rgba[2][sel], rgba[3][sel] = 0x8c, 0x2d, 0x04, 210
f0, f1, c0, c1 = int(f0), int(f1), int(c0), int(c1)
mem = gdal.GetDriverByName("MEM").Create("", c1 - c0, f1 - f0, 4, gdal.GDT_Byte)
mem.SetGeoTransform((gt[0] + c0 * 10, 10, 0, gt[3] - f0 * 10, 0, -10)); mem.SetProjection(proj)
for i in range(4):
    mem.GetRasterBand(i + 1).WriteArray(rgba[i])
mem.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
merc = gdal.Warp("", mem, format="MEM", dstSRS="EPSG:3857", xRes=10, yRes=10, resampleAlg="near")
gdal.Translate(str(VISOR / "tratamiento.png"), merc, format="PNG")
g3 = merc.GetGeoTransform()
m3 = osr.SpatialReference(); m3.ImportFromEPSG(3857); m3.SetAxisMappingStrategy(0)
t3 = osr.CoordinateTransformation(m3, wgs)
o_, s_, _ = t3.TransformPoint(g3[0], g3[3] + g3[5] * merc.RasterYSize)
e_, n_, _ = t3.TransformPoint(g3[0] + g3[1] * merc.RasterXSize, g3[3])
for aux in VISOR.glob("*.aux.xml"):
    aux.unlink()

resumen = dict(
    lluvia_mm=round(LLUVIA_MM, 1), n_edificios_expuestos=int((e_tipo == "edificio").sum()),
    km_via_expuesta=round(float(via_exp.sum()) * 10 / 1000, 1), n_cruces=len(cruces),
    laderas_km2=round(float(laderas.sum()) * 100 / 1e6, 2),
    laderas_limites=[[round(s_, 6), round(o_, 6)], [round(n_, 6), round(e_, 6)]],
    dv_total_m3=round(sum(t["dv_m3"] for t in filas_tabla)),
)
js = ("// Generado por qgis/09_priorizacion.py — no editar a mano\n"
      f"const PRIORIDAD = {json.dumps(dict(resumen=resumen, subcuencas={'type': 'FeatureCollection', 'features': feats}, cruces=top_cruces), ensure_ascii=False)};\n")
(VISOR / "prioridad.js").write_text(js, encoding="utf-8")
(SALIDA / "prioridad.json").write_text(json.dumps(dict(resumen=resumen, subcuencas=filas_tabla, cruces=lista_cruces),
                                                  ensure_ascii=False, indent=1), encoding="utf-8")

# ---------------- 7. RESUMEN ----------------
lin = ["DÓNDE ACTUAR PRIMERO — priorización post-incendio por subcuencas (orientativo)",
       f"Tormenta de proyecto T100: {LLUVIA_MM:.0f} mm · peligro = {PESO_PELIGRO['dv']}·ΔV + {PESO_PELIGRO['laderas']}·laderas",
       f"Valores en riesgo: {resumen['n_edificios_expuestos']} edificios (Catastro) y {resumen['km_via_expuesta']} km de "
       f"vías (OSM) en susceptibilidad alta/muy alta · {len(cruces)} cruces vía-cauce "
       f"({sum(1 for c in cruces if c[2] == 'cruce_carretera')} de carretera o calle)", "",
       f"{'#':>2} {'id':>4} {'km²':>5} {'quem%':>6} {'ΔV m³':>8} {'lad km²':>8} {'peligro':>8} {'expos.':>7} {'índice':>7}  "
       f"{'prioridad':<9} {'edif':>5} {'vía m':>6} {'cruces':>6}"]
for t in filas_tabla:
    lin.append(f"{t['puesto']:>2} {t['id']:>4} {t['area_km2']:5.2f} {t['quemado_pct']:6.0f} {t['dv_m3']:8.0f} "
               f"{t['laderas_km2']:8.2f} {t['peligro']:8.2f} {t['exposicion_n']:7.2f} {t['indice']:7.2f}  "
               f"{t['prioridad']:<9} {t['edificios_eq']:5.1f} {t['via_m_eq']:6d} {t['cruces_eq']:6.1f}")
lin += ["", f"Laderas a proteger en subcuencas de prioridad alta/muy alta: {resumen['laderas_km2']} km²",
        "Cruces vía-cauce con más escorrentía extra (km² efectivos que llegan):"]
for x in top_cruces[:10]:
    lin.append(f"  {x['puesto']:>2}. {x['tipo']:<16} subcuenca {x['subcuenca']:>4} · cuenca {x['cuenca_km2']:6.1f} km² · "
               f"+{x['aumento_km2']:.2f} km² · {x['coords']}")
texto = "\n".join(lin)
print(texto)
(SALIDA / "resumen_priorizacion.txt").write_text(texto + "\n", encoding="utf-8")

# ---------------- 8. FIGURA ----------------
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from matplotlib.lines import Line2D

m = 60
g0, g1, h0, h1 = int(filas.min() - m), int(filas.max() + m), int(cols.min() - m), int(cols.max() + m)
rec = lambda a: a[g0:g1, h0:h1]
Z = ref.ReadAsArray().astype(float)
dy, dx = np.gradient(rec(Z), 10)
pe = np.arctan(np.hypot(dx, dy)); asp = np.arctan2(-dx, dy)
som = np.sin(np.radians(45)) * np.cos(pe) + np.cos(np.radians(45)) * np.sin(pe) * np.cos(np.radians(315) - asp)
xa, ya = gt[0] + h0 * 10, gt[3] - g0 * 10
ext = [xa, xa + (h1 - h0) * 10, ya - (g1 - g0) * 10, ya]
COL = {1: "#fef0d9", 2: "#fdcc8a", 3: "#fc8d59", 4: "#d7301f"}
fig, ax = plt.subplots(figsize=(10.5, 8.2), dpi=130)
ax.imshow(som, cmap="gray", extent=ext, vmin=-0.2, vmax=1)
pr = np.ma.masked_equal(rec(mapa_prio), 0)
ax.imshow(pr, cmap=ListedColormap([COL[i] for i in (1, 2, 3, 4)]), vmin=0.5, vmax=4.5, extent=ext,
          alpha=0.65, interpolation="nearest")
ax.imshow(np.ma.masked_equal(rec(laderas).astype(int), 0), cmap=ListedColormap(["#8c2d04"]),
          extent=ext, interpolation="nearest", alpha=0.9)
ax.contour(rec(np.where(piloto, sub, 0)), levels=np.unique(ids) + 0.5, colors="#333", linewidths=0.4,
           extent=ext, origin="upper")
ax.contour(rec(piloto).astype(int), levels=[0.5], colors="black", linewidths=1.3, extent=ext, origin="upper")
for t in filas_tabla[:6]:
    ff, cc = np.where(piloto & (sub == t["id"]))
    ax.annotate(str(t["puesto"]), (gt[0] + cc.mean() * 10, gt[3] - ff.mean() * 10), ha="center", va="center",
                fontsize=11, fontweight="bold", color="white",
                bbox=dict(boxstyle="circle,pad=0.25", fc="#222", ec="white", lw=1))
for x in lista_cruces[:10]:
    ax.plot(gt[0] + x["col"] * 10, gt[3] - x["fila"] * 10, "D", ms=6, mfc="#2166ac", mec="white", mew=1)
for n_, xp, yp in pueblos:
    if ext[0] < xp < ext[1] and ext[2] < yp < ext[3]:
        ax.plot(xp, yp, "o", ms=5, mfc="white", mec="black")
        ax.annotate(n_, (xp, yp), xytext=(4, 4), textcoords="offset points", fontsize=8, fontweight="bold")
ax.set_xticks([]); ax.set_yticks([])
ax.legend(handles=[Patch(color=COL[i], alpha=0.8, label=f"Prioridad {n.lower()}") for i, n in
                   ((4, "Muy alta"), (3, "Alta"), (2, "Media"), (1, "Baja"))] +
          [Patch(color="#8c2d04", label="Laderas a proteger (severidad moderada-alta\no alta y pendiente ≥ 15°)"),
           Line2D([], [], marker="D", ls="", mfc="#2166ac", mec="white", label="Cruces vía-cauce a revisar (10 primeros)")],
          loc="upper left", bbox_to_anchor=(1.02, 1), fontsize=8.5, frameon=False)
ax.text(1.02, 0.55, "\n".join(f"{t['puesto']}. Subcuenca {t['id']} — {t['prioridad'].lower()}\n"
                              f"    {t['quemado_pct']:.0f} % quemada · +{t['dv_m3'] / 1000:.0f} mil m³\n"
                              f"    {t['edificios_eq']:.0f} edificios · {t['cruces_eq']:.0f} cruces aguas abajo"
                              for t in filas_tabla[:6]),
        transform=ax.transAxes, fontsize=8, va="top", linespacing=1.35)
ax.set_title("Dónde actuar primero tras el incendio — prioridad por subcuencas (orientativo)\n"
             "peligro (escorrentía extra T100 y laderas quemadas) × valores en riesgo aguas abajo", fontsize=11)
fig.text(0.01, 0.01, "MDT05 CC-BY 4.0 scne.es · Edificios: Catastro (INSPIRE) · Vías: © OpenStreetMap · "
         "Severidad: dNBR Sentinel-2 · Norma 5.2-IC · Uso orientativo", fontsize=6.5, color="#555")
fig.tight_layout(rect=[0, 0.02, 1, 1])
fig.savefig(SALIDA / "priorizacion.png")
print("Figura:", SALIDA / "priorizacion.png")
