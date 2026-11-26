# -*- coding: utf-8 -*-
"""
Figura rápida de control de la cuenca piloto (PNG), sin abrir QGIS.
Relieve sombreado + severidad + límite del piloto + cauces + pueblos.
Uso: .\\ejecutar_sin_qgis.bat 03b_figura_piloto.py
"""
import csv
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from osgeo import gdal
gdal.UseExceptions()

P = Path(r"C:\Users\Usuario\Desktop\JAVI\riesgo-inundacion")
F2, F3 = P / "resultados" / "fase2", P / "resultados" / "fase3"

ref = gdal.Open(str(F2 / "mdt_10m.tif")); gt = ref.GetGeoTransform()
Z = ref.ReadAsArray().astype(float)
piloto = gdal.Open(str(F3 / "piloto.tif")).ReadAsArray() == 1
cauce = gdal.Open(str(F2 / "cauces.tif")).ReadAsArray()
cauce = (cauce > 0) & (cauce < 2_000_000_000)
acc = np.abs(gdal.Open(str(F2 / "acumulacion.tif")).ReadAsArray())
sev = gdal.Warp("", str(P / "datos" / "incendio" / "tietar_severidad_20m.tif"), format="MEM",
                resampleAlg="near", xRes=10, yRes=10,
                outputBounds=(gt[0], gt[3] + gt[5] * ref.RasterYSize, gt[0] + gt[1] * ref.RasterXSize, gt[3])
                ).ReadAsArray()

# Recorte alrededor del piloto (margen de 1,5 km)
filas, cols = np.where(piloto)
m = 150
f0, f1 = max(filas.min() - m, 0), min(filas.max() + m, Z.shape[0])
c0, c1 = max(cols.min() - m, 0), min(cols.max() + m, Z.shape[1])
rec = lambda a: a[f0:f1, c0:c1]
Zr, pr, sr, cr, ar = map(rec, (Z, piloto, sev, cauce, acc))

# Sombreado
dy, dx = np.gradient(Zr, 10)
pend = np.arctan(np.hypot(dx, dy)); asp = np.arctan2(-dx, dy)
az, alt = np.radians(315), np.radians(45)
som = np.sin(alt) * np.cos(pend) + np.cos(alt) * np.sin(pend) * np.cos(az - asp)

x0 = gt[0] + c0 * 10; y1 = gt[3] - f0 * 10
extent = [x0, x0 + (c1 - c0) * 10, y1 - (f1 - f0) * 10, y1]

fig, ax = plt.subplots(figsize=(11, 7.5), dpi=130)
ax.imshow(som, cmap="gray", extent=extent, vmin=-0.2, vmax=1)
sev_m = np.ma.masked_where(~np.isin(sr, [1, 2, 3, 4]), sr)
ax.imshow(sev_m, cmap=ListedColormap(["#fee08b", "#fdae61", "#f46d43", "#a50026"]),
          vmin=0.5, vmax=4.5, alpha=0.6, extent=extent, interpolation="nearest")
rio = np.ma.masked_where(~(cr & (ar > 5000)), np.ones_like(Zr))      # cauces > 0,5 km²
ax.imshow(rio, cmap=ListedColormap(["#1f5fbf"]), extent=extent, interpolation="nearest")
ax.contour(pr.astype(int), levels=[0.5], colors="black", linewidths=1.6,
           extent=extent, origin="upper")

with open(P / "datos" / "pueblos_0556.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        x, y = float(r["x_25830"]), float(r["y_25830"])
        if extent[0] < x < extent[1] and extent[2] < y < extent[3] and r["tipo"] == "village":
            ax.plot(x, y, "o", ms=6, mfc="white", mec="black")
            ax.annotate(r["nombre"], (x, y), xytext=(5, 5), textcoords="offset points",
                        fontsize=9, fontweight="bold")

from matplotlib.patches import Patch
from matplotlib.lines import Line2D
ax.legend(handles=[
    Line2D([], [], color="black", lw=1.6, label="Cuenca piloto (39,9 km²)"),
    Line2D([], [], color="#1f5fbf", lw=2, label="Cauces (> 0,5 km²)"),
    Patch(color="#fee08b", label="Severidad baja"), Patch(color="#fdae61", label="Moderada-baja"),
    Patch(color="#f46d43", label="Moderada-alta"), Patch(color="#a50026", label="Alta"),
], loc="lower left", fontsize=8, framealpha=0.9)
ax.set_title("Cuenca piloto: Alberche entre Burgohondo y Navaluenga — incendio de 2026", fontsize=11)
ax.ticklabel_format(style="plain"); ax.tick_params(labelsize=7)
ax.set_xlabel("X (m, ETRS89 UTM 30N)", fontsize=8); ax.set_ylabel("Y (m)", fontsize=8)
fig.text(0.01, 0.01, "Obra derivada de MDT05-cob1 2008-2015 CC-BY 4.0 scne.es · Severidad: dNBR Sentinel-2 · "
         "Pueblos: © OpenStreetMap · Uso orientativo", fontsize=6.5, color="#555")
fig.tight_layout()
fig.savefig(F3 / "piloto_mapa.png")
print("Figura:", F3 / "piloto_mapa.png")
