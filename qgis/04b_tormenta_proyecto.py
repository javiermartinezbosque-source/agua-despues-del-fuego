# -*- coding: utf-8 -*-
"""
FASE 4b — TORMENTA DE PROYECTO Y CAUDAL POR EL MÉTODO RACIONAL (norma 5.2-IC)
Requiere las fases 2, 3 y 4. Usa solo GDAL y numpy.

Sustituye los valores provisionales (PD_T100 = 110 mm, β = 1) por valores de norma
y calcula el caudal punta en Navaluenga con el método racional (Orden FOM/298/2016,
apartado 2.2), antes y después del incendio, para T = 10, 100 y 500 años.

Datos de partida (leídos a mano de las fuentes oficiales — ver README):
  · "Máximas lluvias diarias en la España peninsular" (Ministerio de Fomento, DGC 1999),
    hoja 2-3 Salamanca, georreferenciada con su cuadrícula UTM:
       P̄ (media de la máxima precipitación diaria anual) ≈ 70 mm como media areal
          de la cuenca (isolíneas de 65 mm en la punta norte a 75 mm en el sur);
       Cv = 0,35 (la cuenca queda entre dos isolíneas de 0,35).
    Cuantiles K_T de la ley SQRT-ET max: tabla 7.1 de la misma publicación.
  · 5.2-IC, figura 2.4: índice de torrencialidad I1/Id = 10.
  · 5.2-IC, figura 2.9 y tabla 2.5: región 31 → βm = 0,90 · Δ50 = 0,20 ·
       F_T: T10 = 1,00 · T100 = 1,26 · T500 = 1,45.
    La región 24 limita al norte (βm = 1,10; F100 = 1,36): se calcula como contraste.

Fórmulas (5.2-IC):
  Pd = P̄ · K_T                                    KA = 1 − log10(A) / 15
  Id = Pd · KA / 24                                Fa = (I1/Id)^(3,5287 − 2,5287 · tc^0,1)
  I(T, tc) = Id · Fa                               tc = 0,3 · Lc^0,76 · Jc^−0,19   (h, km)
  Kt = 1 + tc^1,25 / (tc^1,25 + 14)
  P0 = P0i · β     con β = βm · F_T (valor medio) o (βm − Δ50) · F_T (drenaje transversal)
  C  = (Pd·KA/P0 − 1)(Pd·KA/P0 + 23) / (Pd·KA/P0 + 11)²    (0 si Pd·KA ≤ P0)
  Q_T = I(T, tc) · C · A · Kt / 3,6               (cuenca heterogénea: C medio de las celdas)

⚠️ Solo cuenta la intercuenca piloto (39,9 km²), no el Alberche que entra desde aguas
   arriba: es el caudal que APORTA la cuenca quemada, no el caudal total del río.

Resultados: resultados/fase4/parametros_norma.json y resumen_tormenta_proyecto.txt
Uso: .\\ejecutar_sin_qgis.bat 04b_tormenta_proyecto.py
"""
import json
from pathlib import Path

import numpy as np
from osgeo import gdal
gdal.UseExceptions()

# ---------------- CONFIGURACIÓN ----------------
P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3, F4 = (P / "resultados" / f for f in ("fase2", "fase3", "fase4"))
PUNTO_SALIDA = (355132.5, 4474427.5)      # Alberche en Navaluenga (fase 3)

P_MEDIA = 70.0          # mm — P̄ areal, hoja 2-3 del mapa de máximas lluvias diarias
CV = 0.35               # coeficiente de variación, misma hoja
K_T = {10: 1.438, 100: 2.220, 500: 2.831}      # tabla 7.1 (SQRT-ET max) para Cv = 0,35
I1_ID = 10.0            # figura 2.4 de la 5.2-IC
REGIONES = {            # tabla 2.5 de la 5.2-IC: βm, Δ50, F_T
    31: {"bm": 0.90, "d50": 0.20, "FT": {10: 1.00, 100: 1.26, 500: 1.45}},
    24: {"bm": 1.10, "d50": 0.15, "FT": {10: 1.00, 100: 1.36, 500: 1.63}},
}
REGION = 31
T_LISTA = (10, 100, 500)
MOV = {1: (-1, 1), 2: (-1, 0), 3: (-1, -1), 4: (0, -1), 5: (1, -1), 6: (1, 0), 7: (1, 1), 8: (0, 1)}

leer = lambda p: gdal.Open(str(p)).ReadAsArray()
ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
H, W = ref.RasterYSize, ref.RasterXSize
piloto = leer(F3 / "piloto.tif") == 1
mdt = leer(F2 / "mdt_10m.tif").astype(np.float64)
direc = np.abs(leer(F2 / "direccion.tif")).astype(np.int16)

# ---------------- 1. TIEMPO DE CONCENTRACIÓN (recorrido más largo) ----------------
idx = np.flatnonzero(piloto); N = idx.size
pos = -np.ones(H * W, np.int64); pos[idx] = np.arange(N)
filas, cols = np.divmod(idx, W)
d = direc.ravel()[idx]
df = np.array([MOV.get(k, (0, 0))[0] for k in range(9)])[np.clip(d, 0, 8)]
dc = np.array([MOV.get(k, (0, 0))[1] for k in range(9)])[np.clip(d, 0, 8)]
f2, c2 = filas + df, cols + dc
ok = (d >= 1) & (d <= 8) & (f2 >= 0) & (f2 < H) & (c2 >= 0) & (c2 < W)
sig = np.full(N, -1, np.int64); sig[ok] = pos[f2[ok] * W + c2[ok]]
salida = pos[int((gt[3] - PUNTO_SALIDA[1]) / 10) * W + int((PUNTO_SALIDA[0] - gt[0]) / 10)]
sig[salida] = -1
largo = np.where((df != 0) & (dc != 0), 14.142, 10.0)
L = largo.copy()                                   # distancia por el flujo hasta la salida (m)
for _ in range(20000):
    nuevo = largo + np.where(sig >= 0, L[np.maximum(sig, 0)], 0)
    if np.array_equal(nuevo, L):
        break
    L = nuevo
inicio = int(np.argmax(L))
z = mdt.ravel()[idx]
LC_KM = float(L[inicio] / 1000)
JC = float((z[inicio] - z[salida]) / L[inicio])
TC_H = 0.3 * LC_KM ** 0.76 * JC ** -0.19
A_KM2 = N * 100 / 1e6
KA = 1 - np.log10(A_KM2) / 15
FA = I1_ID ** (3.5287 - 2.5287 * TC_H ** 0.1)
KT_UNIF = 1 + TC_H ** 1.25 / (TC_H ** 1.25 + 14)


# ---------------- 2. CAUDAL POR EL MÉTODO RACIONAL ----------------
def coef_c(pd_ka, p0):
    r = np.where(p0 > 0, pd_ka / np.maximum(p0, 1e-6), 0)
    c = np.where(r > 1, (r - 1) * (r + 23) / (r + 11) ** 2, 0)
    return np.where(p0 == 0, 1.0, c)


p0i = {e: leer(F4 / f"p0_{e}.tif").astype(np.float64).ravel()[idx] for e in ("pre", "post")}
VARIANTES = {   # nombre: (región, usar Δ50)
    "central": (REGION, False),            # valor medio regional (βm · F_T)
    "conservador": (REGION, True),         # drenaje transversal: (βm − Δ50) · F_T
    "region_24": (24, False),              # región vecina, como contraste
}
res = {"P_media_mm": P_MEDIA, "Cv": CV, "I1_Id": I1_ID, "region": REGION, "area_km2": round(A_KM2, 2),
       "Lc_km": round(LC_KM, 2), "Jc": round(JC, 4), "tc_h": round(TC_H, 2), "KA": round(KA, 4),
       "Fa": round(FA, 3), "Kt": round(KT_UNIF, 3), "T": {}}
for T in T_LISTA:
    pd = P_MEDIA * K_T[T]
    i_d = pd * KA / 24
    I = i_d * FA
    fila = {"K_T": K_T[T], "Pd_mm": round(pd, 1), "Id_mmh": round(i_d, 2), "I_mmh": round(I, 2),
            "lluvia_tc_mm": round(I * TC_H, 1), "beta": {}, "C": {}, "Q_m3s": {}}
    for nombre, (reg, con_d50) in VARIANTES.items():
        R = REGIONES[reg]
        beta = (R["bm"] - (R["d50"] if con_d50 else 0)) * R["FT"][T]
        fila["beta"][nombre] = round(beta, 3)
        fila["C"][nombre], fila["Q_m3s"][nombre] = {}, {}
        for e in ("pre", "post"):
            C = coef_c(pd * KA, p0i[e] * beta)
            c_med = float(C.mean())
            fila["C"][nombre][e] = round(c_med, 3)
            fila["Q_m3s"][nombre][e] = round(I * c_med * A_KM2 * KT_UNIF / 3.6, 1)
    res["T"][str(T)] = fila
(F4 / "parametros_norma.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")

# ---------------- 3. RESUMEN ----------------
lin = ["TORMENTA DE PROYECTO Y MÉTODO RACIONAL (5.2-IC) — intercuenca piloto hasta Navaluenga",
       f"A = {A_KM2:.1f} km² · Lc = {LC_KM:.2f} km · Jc = {JC:.3f} · tc = {TC_H:.2f} h · "
       f"KA = {KA:.3f} · Fa = {FA:.2f} · Kt = {KT_UNIF:.3f}",
       f"P̄ = {P_MEDIA} mm · Cv = {CV} · I1/Id = {I1_ID} · región β = {REGION}", ""]
for T in T_LISTA:
    f_ = res["T"][str(T)]
    lin.append(f"T = {T} años: Pd = {f_['Pd_mm']} mm · I(T,tc) = {f_['I_mmh']} mm/h "
               f"({f_['lluvia_tc_mm']} mm en {TC_H:.1f} h)")
    for nombre in VARIANTES:
        lin.append(f"   {nombre:12s} β = {f_['beta'][nombre]:.3f} · C {f_['C'][nombre]['pre']:.3f} → "
                   f"{f_['C'][nombre]['post']:.3f} · Q {f_['Q_m3s'][nombre]['pre']:.1f} → "
                   f"{f_['Q_m3s'][nombre]['post']:.1f} m³/s "
                   f"(+{(f_['Q_m3s'][nombre]['post'] / max(f_['Q_m3s'][nombre]['pre'], 1e-6) - 1) * 100:.0f} %)")
texto = "\n".join(lin)
(F4 / "resumen_tormenta_proyecto.txt").write_text(texto, encoding="utf-8")
print(texto)
