# -*- coding: utf-8 -*-
"""
FASE 7 — ANIMACIÓN DEL RECORRIDO DE LA ESCORRENTÍA (antes y después del incendio)
Requiere las fases 2 a 5. Usa solo GDAL y numpy.

Qué simula (modelo SIMPLIFICADO, para visualizar):
  La tormenta de proyecto de 100 años de la fase 4b: lluvia uniforme de intensidad
  I(T, tc) durante el tiempo de concentración tc (la hipótesis del método racional).
  En cada celda de 10 m, la parte de la lluvia que escurre es C·lluvia, con el
  coeficiente C de la norma 5.2-IC (Pd·KA frente a P0 = P0i·β, con el P0 de la
  fase 4 y el β regional). El pico simulado se contrasta con el método racional. Esa agua baja por la dirección de flujo
  (r.watershed, D8) a la velocidad de cada celda:
    - Ladera: V = k·√S (método "upland" del NRCS, NEH 630 cap. 15), con k
      según la cobertura: bosque con hojarasca 0,76 m/s; matorral 1,52;
      pasto 2,13; cultivo 2,74; suelo desnudo 3,05; urbano 6,10.
      Después del incendio, k se acerca al de suelo desnudo según la
      severidad (mismo factor f de la fase 4): el agua corre más rápido.
    - Cauce (cuenca > 0,25 km²): V = 4,57·√S, entre 1 y 3 m/s.

  Este script calcula el hidrograma en Navaluenga y exporta la RED DE FLUJO
  (celda siguiente, tiempo para cruzar cada celda y coeficiente C) en un
  archivo binario. El navegador usa esa red para mover "partículas" de agua
  en tiempo real (visor/animacion.html).

⚠️ No es un modelo hidráulico: no hay calados, ni desbordamientos, ni
   laminación, ni infiltración durante el recorrido. Solo cuenta el agua
   generada DENTRO de la cuenca piloto (no el Alberche que entra desde
   aguas arriba). Los caudales son orientativos.

Resultados: visor/datos/red_flujo.bin y visor/datos/animacion.js
Uso: .\\ejecutar_sin_qgis.bat 07_animacion_escorrentia.py
"""
import json
import shutil
from pathlib import Path

import numpy as np
from osgeo import gdal, osr
gdal.UseExceptions()

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3, F4 = (P / "resultados" / f for f in ("fase2", "fase3", "fase4"))
SALIDA = P / "visor" / "datos"

# Tormenta de proyecto de la 5.2-IC (fase 4b): lluvia uniforme de intensidad I(T, tc)
# durante el tiempo de concentración tc, como supone el método racional.
T_RETORNO = 100
_norma = json.loads((F4 / "parametros_norma.json").read_text(encoding="utf-8"))
_t = _norma["T"][str(T_RETORNO)]
DURACION_MIN = int(round(_norma["tc_h"] * 60))           # minutos que dura (= tc)
INTENSIDAD = _t["I_mmh"]                                  # mm/h
TORMENTA_MM = INTENSIDAD * DURACION_MIN / 60              # lluvia total de la tormenta
PD_KA = _t["Pd_mm"] * _norma["KA"]                        # lluvia diaria corregida, para calcular C
BETA = _t["beta"]["central"]                              # coeficiente corrector regional
Q_RACIONAL = _t["Q_m3s"]["central"]                       # para contrastar el pico simulado
TOTAL_MIN = 480         # duración de la animación
UMBRAL_CAUCE_KM2 = 0.25
PUNTO_SALIDA = (355132.5, 4474427.5)    # Alberche en Navaluenga (fase 3)
M3_POR_PARTICULA = 100  # cada punto de la animación representa 100 m³ (≈ 4 camiones cisterna)

K_COBERTURA = {10: 0.76, 20: 1.52, 30: 2.13, 40: 2.74, 50: 6.10, 60: 3.05, 80: 3.05, 90: 1.52, 100: 3.05}
K_QUEMADO = 3.05
F_SEVERIDAD = {0: 0.0, 1: 0.25, 2: 0.5, 3: 0.75, 4: 1.0}
MOV = {1: (-1, 1), 2: (-1, 0), 3: (-1, -1), 4: (0, -1), 5: (1, -1), 6: (1, 0), 7: (1, 1), 8: (0, 1)}

leer = lambda p: gdal.Open(str(p)).ReadAsArray()
ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
H, W = ref.RasterYSize, ref.RasterXSize

piloto = leer(F3 / "piloto.tif") == 1
direc = np.abs(leer(F2 / "direccion.tif")).astype(np.int16)
pend = np.tan(np.radians(leer(F2 / "pendiente.tif").astype(np.float32)))
S = np.clip(pend, 0.005, 2.0)
acc_km2 = np.abs(leer(F2 / "acumulacion.tif")) * 100 / 1e6
cauce = acc_km2 >= UMBRAL_CAUCE_KM2
cob = leer(F4 / "cobertura_worldcover.tif")
sev = gdal.Warp("", str(P / "datos" / "incendio" / "tietar_severidad_20m.tif"), format="MEM",
                outputBounds=(gt[0], gt[3] + gt[5] * H, gt[0] + gt[1] * W, gt[3]),
                xRes=10, yRes=10, resampleAlg="near").ReadAsArray()
f_sev = np.zeros((H, W), np.float32)
for s_, v in F_SEVERIDAD.items():
    f_sev[sev == s_] = v

# ---------------- 1. RED DE FLUJO DENTRO DEL PILOTO ----------------
idx_piloto = np.flatnonzero(piloto)
N = idx_piloto.size
pos_en_lista = -np.ones(H * W, np.int64); pos_en_lista[idx_piloto] = np.arange(N)
filas, cols = np.divmod(idx_piloto, W)
d = direc.ravel()[idx_piloto]
df = np.array([MOV.get(int(k), (0, 0))[0] for k in range(9)])[np.clip(d, 0, 8)]
dc = np.array([MOV.get(int(k), (0, 0))[1] for k in range(9)])[np.clip(d, 0, 8)]
f2, c2 = filas + df, cols + dc
dentro = (d >= 1) & (d <= 8) & (f2 >= 0) & (f2 < H) & (c2 >= 0) & (c2 < W)
siguiente = np.full(N, -1, np.int64)                   # -1 = sale del piloto
siguiente[dentro] = pos_en_lista[f2[dentro] * W + c2[dentro]]
fs, cs = int((gt[3] - PUNTO_SALIDA[1]) / 10), int((PUNTO_SALIDA[0] - gt[0]) / 10)
salida = pos_en_lista[fs * W + cs]
if salida >= 0:
    siguiente[salida] = -1
largo = np.where((df != 0) & (dc != 0), 14.142, 10.0)  # m recorridos en la celda


# ---------------- 2. COEFICIENTE C Y VELOCIDADES ----------------
def coef_c(p0):
    """C de la 5.2-IC: lluvia diaria corregida Pd·KA frente al umbral P0 = P0i·β."""
    p0 = p0 * BETA
    r = np.where(p0 > 0, PD_KA / np.maximum(p0, 1e-6), 0)
    c = np.where(r > 1, (r - 1) * (r + 23) / (r + 11) ** 2, 0)
    return np.where(p0 == 0, 1.0, c)


AREA = 100.0                                         # m² por celda
k_base = np.vectorize(lambda v: K_COBERTURA.get(int(v), 1.52))(cob.ravel()[idx_piloto]).astype(np.float32)
s_cel = S.ravel()[idx_piloto]
es_cauce = cauce.ravel()[idx_piloto]


def escenario(nombre):
    """Devuelve C y los minutos que tarda el agua en cruzar cada celda."""
    C = coef_c(leer(F4 / f"p0_{nombre}.tif").astype(np.float32).ravel()[idx_piloto])
    k = k_base.copy()
    if nombre == "post":
        f = f_sev.ravel()[idx_piloto]
        k = np.where(k < K_QUEMADO, k + f * (K_QUEMADO - k), k)
    v = np.where(es_cauce, np.clip(4.57 * np.sqrt(s_cel), 1.0, 3.0), np.clip(k * np.sqrt(s_cel), 0.05, 3.0))
    return C, largo / v / 60


def tiempo_hasta_salida(dt):
    """Minutos desde cada celda hasta salir del piloto: T = dt + T(siguiente).
    Se resuelve repitiendo la suma hasta que no cambia (tantas veces como el camino más largo)."""
    T = dt.copy()
    tiene_sig = siguiente >= 0
    for _ in range(20000):
        nuevo = dt + np.where(tiene_sig, T[np.maximum(siguiente, 0)], 0)
        if np.allclose(nuevo, T):
            break
        T = nuevo
    return T


# ---------------- 3. HIDROGRAMA EN NAVALUENGA ----------------
res = {}
for esc in ("pre", "post"):
    C, dt = escenario(esc)
    T = tiempo_hasta_salida(dt)
    vol_min = C * AREA * TORMENTA_MM / 1000 / DURACION_MIN       # m³ que escurren por minuto de lluvia
    # Respuesta a 1 minuto de lluvia (m³ por minuto que salen) y suma de los 60 minutos de lluvia
    h, _ = np.histogram(T, bins=np.arange(TOTAL_MIN + 2) - 0.5, weights=vol_min)
    q = np.zeros(TOTAL_MIN + 1)
    for j in range(DURACION_MIN):
        q[j:] += h[: TOTAL_MIN + 1 - j]
    q_m3s = q / 60
    res[esc] = {"C": C, "dt": dt, "q": q_m3s, "vol": float(vol_min.sum() * DURACION_MIN),
                "t_mediana": float(np.median(T))}

# ---------------- 4. RED DE FLUJO PARA EL NAVEGADOR ----------------
f0_, c0_ = int(filas.min()), int(cols.min())
nf, nc = int(filas.max()) - f0_ + 1, int(cols.max()) - c0_ + 1
# Esquinas de la grilla (centros de celda) en lat/lon: el navegador las usa para
# colocar cada celda en el mapa con una transformación afín (error < 1 m en 10 km)
utm = osr.SpatialReference(); utm.ImportFromEPSG(25830); utm.SetAxisMappingStrategy(0)
wgs = osr.SpatialReference(); wgs.ImportFromEPSG(4326); wgs.SetAxisMappingStrategy(0)
tr = osr.CoordinateTransformation(utm, wgs)


def latlon(fila, col):
    x = gt[0] + (c0_ + col + 0.5) * 10; y = gt[3] - (f0_ + fila + 0.5) * 10
    lon, lat, _ = tr.TransformPoint(x, y)
    return [round(lat, 7), round(lon, 7)]


partes = [siguiente.astype("<i4"),
          (filas - f0_).astype("<u2"), (cols - c0_).astype("<u2"),
          np.clip(np.round(res["pre"]["dt"] * 1000), 1, 65535).astype("<u2"),     # milésimas de minuto
          np.clip(np.round(res["post"]["dt"] * 1000), 1, 65535).astype("<u2"),
          np.clip(np.round(res["pre"]["C"] * 255), 0, 255).astype("u1"),
          np.clip(np.round(res["post"]["C"] * 255), 0, 255).astype("u1")]
with open(SALIDA / "red_flujo.bin", "wb") as fh:
    for p in partes:
        fh.write(p.tobytes())
shutil.rmtree(SALIDA / "anim", ignore_errors=True)        # fotogramas PNG de la versión anterior

# ---------------- 5. DATOS PARA LA WEB ----------------
datos = {"n_celdas": int(N), "grilla": {"filas": nf, "cols": nc, "origen": latlon(0, 0),
                                        "fin_col": latlon(0, nc - 1), "fin_fila": latlon(nf - 1, 0)},
         "total_min": TOTAL_MIN, "tormenta_mm": round(TORMENTA_MM, 1), "duracion_min": DURACION_MIN,
         "t_retorno": T_RETORNO, "intensidad_mmh": INTENSIDAD, "pd_mm": _t["Pd_mm"], "beta": BETA,
         "q_racional": Q_RACIONAL,
         "m3_por_particula": M3_POR_PARTICULA}
for esc in ("pre", "post"):
    r = res[esc]
    datos[esc] = {"pico_m3s": round(float(r["q"].max()), 1), "minuto_pico": int(r["q"].argmax()),
                  "c_medio": round(float(r["C"].mean()), 3), "volumen_escorrentia_m3": round(r["vol"]),
                  "particulas": int(round(r["vol"] / M3_POR_PARTICULA)),
                  "hidrograma": [round(float(x), 2) for x in r["q"]]}
(SALIDA / "animacion.js").write_text(
    "// Generado por qgis/07_animacion_escorrentia.py — no editar a mano\n"
    f"const ANIMACION = {json.dumps(datos)};\n", encoding="utf-8")

for esc in ("pre", "post"):
    r = datos[esc]
    print(f"{esc}: C medio {r['c_medio']} · volumen {r['volumen_escorrentia_m3']:,} m³ · "
          f"pico {r['pico_m3s']} m³/s en el minuto {r['minuto_pico']} · {r['particulas']} partículas · "
          f"tiempo mediano hasta Navaluenga {res[esc]['t_mediana']:.0f} min")
print(f"Celdas: {N:,} · red_flujo.bin: {(SALIDA / 'red_flujo.bin').stat().st_size / 1e6:.1f} MB")
