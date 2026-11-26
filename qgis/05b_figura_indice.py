# -*- coding: utf-8 -*-
"""
Figura de control del índice (antes / después) y aumento de la escorrentía
aportada en puntos clave. Uso: .\\ejecutar_sin_qgis.bat 05b_figura_indice.py
"""
import csv
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from osgeo import gdal
gdal.UseExceptions()

P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3, F5 = (P / "resultados" / f for f in ("fase2", "fase3", "fase5"))
leer = lambda p: gdal.Open(str(p)).ReadAsArray()
ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
Z = ref.ReadAsArray().astype(float)
piloto = leer(F3 / "piloto.tif") == 1
pre, post = leer(F5 / "clase_pre.tif"), leer(F5 / "clase_post.tif")
e_pre = np.abs(leer(F5 / "escorrentia_aportada_pre.tif")) * 100 / 1e6
e_post = np.abs(leer(F5 / "escorrentia_aportada_post.tif")) * 100 / 1e6

# ---- Escorrentía aportada en puntos clave ----
PUNTOS = {
    "Garganta quemada principal (17 km²), en su desembocadura": (351182.5, 4473997.5),
    "Garganta quemada de 6 km², en su desembocadura": (353362.5, 4474227.5),
    "Alberche en Navaluenga": (355132.5, 4474427.5),
}
lineas = ["Escorrentía aportada aguas arriba (km² efectivos = Σ área × C), T100:"]
aumentos = {}
for clave, (nombre, (x, y)) in zip(("garganta_17", "garganta_6", "navaluenga"), PUNTOS.items()):
    f, c = int((gt[3] - y) / 10), int((x - gt[0]) / 10)
    a, b = e_pre[f, c], e_post[f, c]
    aumentos[clave] = round(float((b / a - 1) * 100))
    lineas.append(f"  {nombre}: antes {a:.2f} · después {b:.2f}  (+{(b / a - 1) * 100:.0f} %)")
texto = "\n".join(lineas)
print(texto)
(F5 / "escorrentia_puntos.txt").write_text(texto + "\n", encoding="utf-8")
import json
(F5 / "escorrentia_puntos.json").write_text(json.dumps(aumentos), encoding="utf-8")   # lo lee la fase 6

# ---- Figura ----
filas, cols = np.where(piloto)
m = 60
f0, f1, c0, c1 = filas.min() - m, filas.max() + m, cols.min() - m, cols.max() + m
rec = lambda a: a[f0:f1, c0:c1]
dy, dx = np.gradient(rec(Z), 10)
pend = np.arctan(np.hypot(dx, dy)); asp = np.arctan2(-dx, dy)
som = np.sin(np.radians(45)) * np.cos(pend) + np.cos(np.radians(45)) * np.sin(pend) * np.cos(np.radians(315) - asp)
x0, y1 = gt[0] + c0 * 10, gt[3] - f0 * 10
ext = [x0, x0 + (c1 - c0) * 10, y1 - (f1 - f0) * 10, y1]
cmap = ListedColormap(["#1a9850", "#a6d96a", "#fee08b", "#f46d43", "#a50026"])
nombres = ["Muy baja", "Baja", "Media", "Alta", "Muy alta"]

pueblos = []
with open(P / "datos" / "pueblos_0556.csv", encoding="utf-8") as fh:
    for r in csv.DictReader(fh):
        x, y = float(r["x_25830"]), float(r["y_25830"])
        if r["tipo"] == "village" and ext[0] < x < ext[1] and ext[2] < y < ext[3]:
            pueblos.append((r["nombre"], x, y))

fig, axes = plt.subplots(1, 3, figsize=(16, 7.2), dpi=120)
for ax, (titulo, capa) in zip(axes, [("Antes del incendio", pre), ("Después del incendio", post), ("", None)]):
    ax.imshow(som, cmap="gray", extent=ext, vmin=-0.2, vmax=1)
    if capa is not None:
        v = np.ma.masked_where((rec(capa) < 3) | ~rec(piloto), rec(capa))   # solo clases media a muy alta
        ax.imshow(v, cmap=cmap, vmin=0.5, vmax=5.5, extent=ext, interpolation="nearest")
        ax.set_title(titulo + "\n(clases media a muy alta)", fontsize=10)
    else:
        r = np.where(rec(e_pre) > 0.001, rec(e_post) / np.maximum(rec(e_pre), 1e-9) - 1, 0) * 100
        r = np.ma.masked_where(~rec(piloto) | (rec(e_pre) < 0.05), r)    # cauces con > 0,05 km² efectivos
        im = ax.imshow(r, cmap="Reds", vmin=0, vmax=100, extent=ext, interpolation="nearest")
        fig.colorbar(im, ax=ax, shrink=0.6, label="% de aumento de escorrentía aportada")
        ax.set_title("Aumento de la escorrentía aportada\npor el incendio (red de drenaje)", fontsize=10)
    ax.contour(rec(piloto).astype(int), levels=[0.5], colors="black", linewidths=1.2,
               extent=ext, origin="upper")
    for n_, x, y in pueblos:
        ax.plot(x, y, "o", ms=5, mfc="white", mec="black")
        ax.annotate(n_, (x, y), xytext=(4, 4), textcoords="offset points", fontsize=8, fontweight="bold")
    ax.set_xticks([]); ax.set_yticks([])
axes[0].legend(handles=[Patch(color=cmap(i), label=nombres[i]) for i in (2, 3, 4)],
               loc="lower left", fontsize=8, framealpha=0.9)
fig.suptitle("Susceptibilidad a inundación (orientativa) — cuenca piloto Burgohondo–Navaluenga", fontsize=12)
fig.text(0.01, 0.01, "Obra derivada de MDT05-cob1 2008-2015 CC-BY 4.0 scne.es · ESA WorldCover 2021 · SoilGrids (ISRIC) · "
         "Severidad: dNBR Sentinel-2 · P0 según norma 5.2-IC · Uso orientativo, no sustituye al SNCZI", fontsize=6.5, color="#555")
fig.tight_layout(rect=[0, 0.03, 1, 0.95])
fig.savefig(F5 / "indice_antes_despues.png")
print("Figura:", F5 / "indice_antes_despues.png")
