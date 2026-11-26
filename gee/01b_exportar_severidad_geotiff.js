// ============================================================
// FASE 1b — EXPORTAR LA SEVERIDAD COMO GEOTIFF (para QGIS)
// Script independiente: NO necesita correr la fase 1 completa.
// Lee el asset que ya exportó la fase 1 (tietar_severidad_v1) y lo
// manda a Drive como GeoTIFF, en el mismo sistema que el MDT05 del CNIG.
//
// Uso: pegar en un script NUEVO de GEE > Run > pestaña Tasks > RUN.
// Resultado: Drive/Tietar_Postincendio/tietar_severidad_20m.tif
// Guardarlo en: riesgo-inundacion/datos/incendio/
// ============================================================

var ASSET = 'projects/my-project-javier-464019/assets/tietar_severidad_v1';

var img = ee.Image(ASSET);
print('Bandas del asset:', img.bandNames());
print('Propiedades (fechas, offset):', img.toDictionary());

// Banda de severidad: 0 no quemado · 1 baja · 2 moderada-baja
// 3 moderada-alta · 4 alta · 255 fuera del perímetro (nodata)
var severidad = img.select('severidad').toByte();

Map.centerObject(img, 10);
Map.addLayer(severidad.updateMask(severidad.neq(255)),
  {min: 0, max: 4, palette: ['1a9850', 'fee08b', 'fdae61', 'f46d43', 'a50026']},
  'Severidad (control)');

// ---- Opción rápida: enlace de descarga directa (sin pasar por Drive) ----
// Aparece en la consola (pestaña Console) como un enlace: clic y se baja
// un .zip con el GeoTIFF. Sirve para archivos pequeños (hasta ~32 MB),
// y este ráster de 1 banda tipo Byte a 20 m ocupa bastante menos.
var url = severidad.getDownloadURL({
  name: 'tietar_severidad_20m',
  region: img.geometry(),
  scale: 20,
  crs: 'EPSG:25830',
  format: 'GEO_TIFF'
});
print('Descarga directa (clic):', ui.Label({value: 'tietar_severidad_20m.tif', targetUrl: url}));

// ---- Opción Drive: tarea en la pestaña Tasks (hay que pulsar RUN) ----
Export.image.toDrive({
  image: severidad,
  description: 'Tietar_severidad_GeoTIFF',
  folder: 'Tietar_Postincendio',
  fileNamePrefix: 'tietar_severidad_20m',
  region: img.geometry(),
  scale: 20,
  crs: 'EPSG:25830',
  maxPixels: 1e10,
  formatOptions: {cloudOptimized: true, noData: 255}
});
