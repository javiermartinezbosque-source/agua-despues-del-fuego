# 💧 Agua después del fuego — susceptibilidad a inundación post-incendio

**🌐 Visor interactivo:** https://javiermartinezbosque-source.github.io/agua-despues-del-fuego/  
**🌧️ Animación de la escorrentía:** https://javiermartinezbosque-source.github.io/agua-despues-del-fuego/animacion.html

¿Cuánto cambia la respuesta de una cuenca ante una tormenta después de un gran incendio forestal? El caso de estudio es el incendio de Burgohondo – Valle del Tiétar (Ávila), de julio y agosto de 2026. La cuenca piloto es el **Alberche entre Burgohondo y Navaluenga**: 39,9 km², de los que el 62 % se quemó.

> ⚠️ Es un trabajo **orientativo y educativo**. No sustituye a la cartografía oficial (SNCZI) ni a los avisos de AEMET o Protección Civil.

## Resultados principales

| | Sin incendio | Con incendio | Cambio |
|---|---|---|---|
| Umbral de escorrentía P₀ en la zona quemada | 35,7 mm | 18,9 mm | −47 % |
| Coeficiente de escorrentía medio (T100) | 0,36 | 0,50 | +40 % |
| Caudal T100 en Navaluenga (método racional, 5.2-IC) | 136 m³/s | 191 m³/s | +40 % |
| Escorrentía aportada por la garganta quemada principal | | | +64 % |
| Superficie con pérdida clara de vegetación (ΔNDVI ≥ 0,2) | | 12,7 km² | 32 % de la cuenca |

El efecto relativo del incendio baja a medida que la tormenta es más extrema: +49 % de caudal para T = 10 años, +40 % para T = 100 y +36 % para T = 500. Con lluvias muy intensas el suelo se satura igual, con o sin vegetación.

## Dónde actuar primero

Saber que aumenta la escorrentía no basta. La pregunta práctica tras un incendio es **dónde actuar primero**, con recursos limitados y antes de las lluvias de otoño. Siguiendo la lógica de las evaluaciones de emergencia post-incendio (como los equipos BAER de EE. UU.), cada subcuenca se puntúa con dos componentes:

- **Peligro:** la escorrentía extra que genera con la tormenta de 100 años y sus laderas quemadas en pendiente.
- **Valores en riesgo:** lo que tiene aguas abajo, es decir, edificios del Catastro y vías y cruces con arroyos de OpenStreetMap en zona de susceptibilidad alta.

Cada edificio o cruce se reparte entre las subcuencas según cuánta agua extra le llega de cada una por la red de drenaje.

El resultado:
- **Prioridad muy alta:** 2 gargantas al suroeste de Navaluenga. Una es la que más agua extra aporta (unos 110 000 m³); la otra tiene 47 edificios expuestos aguas abajo.
- **Prioridad alta:** otras 2 subcuencas.
- **Laderas a proteger:** 4,9 km², candidatas a acolchado (*mulching*) o barreras.
- **Cruces a revisar:** 10 cruces de pistas con arroyos, que recibirían entre un 61 % y un 116 % más de agua.

![Prioridad de actuación por subcuencas](figuras/priorizacion.png)

![Índice de susceptibilidad antes y después del incendio](figuras/indice_antes_despues.png)

## Método

| Fase | Script | Qué hace |
|---|---|---|
| 1 | `gee/01_perimetro_severidad.js` (Google Earth Engine) | Perímetro y severidad del incendio (dNBR de Sentinel-2) |
| 1b | `gee/01b_exportar_severidad_geotiff.js` | Exporta la severidad a GeoTIFF |
| 2 | `qgis/02_factores_relieve.py` | MDT05 del IGN a 10 m: cauces, subcuencas, pendiente, TWI, HAND y distancia a cauces (GRASS) |
| 3 | `qgis/03_cuenca_piloto.py` | Delimitación de la intercuenca piloto |
| 4 | `qgis/04_umbral_escorrentia.py` | Umbral de escorrentía P₀ de la norma 5.2-IC (ESA WorldCover + SoilGrids + pendiente), antes y después del incendio según la severidad |
| 4b | `qgis/04b_tormenta_proyecto.py` | Tormenta de proyecto de la 5.2-IC (T = 10, 100 y 500 años) y caudal por el método racional |
| 5 | `qgis/05_indice_susceptibilidad.py` | Índice multicriterio AHP de 5 factores (HAND, escorrentía aportada, distancia al cauce, pendiente y TWI), razón de consistencia 0,015 |
| 6 | `qgis/06_exportar_visor.py` | Exporta las capas a PNG y GeoJSON para la web |
| 7 | `qgis/07_animacion_escorrentia.py` | Red de flujo D8 con tiempos de paso (NRCS) e hidrograma de la tormenta de 100 años |
| 8 | `qgis/08_vegetacion_sentinel2.py` | Sentinel-2 L2A (AWS Open Data) en falso color infrarrojo y pérdida de NDVI |
| 9 | `qgis/09_priorizacion.py` | Priorización post-incendio por subcuencas: √(peligro × exposición), con la exposición en escala logarítmica. Además, laderas a proteger y cruces vía-cauce a revisar |
| 10 | `qgis/10_validacion.py` | Validación frente al SNCZI y sensibilidad de los pesos AHP |

Los resúmenes numéricos de cada fase están en [`resumenes/`](resumenes/).

### Tormenta de proyecto (norma 5.2-IC, Orden FOM/298/2016)
- **Lluvia diaria:** mapa *Máximas lluvias diarias en la España peninsular* (DGC, 1999), hoja 2-3, georreferenciado sobre la cuenca. Da P̄ ≈ 70 mm y Cv = 0,35, de donde salen Pd = 101 / 155 / 198 mm para T = 10 / 100 / 500 años.
- **Cuenca:** A = 39,9 km², L = 12,9 km, J = 0,095, tc = 3,27 h, KA = 0,893, I₁/Id = 10.
- **Coeficiente corrector β:** región 31 de la tabla 2.5 (βm = 0,90 y F₁₀₀ = 1,26, de modo que β = 1,13).
- **Caudal:** Q = I·C·A·Kt / 3,6, con Kt = 1,24.

### Validación
- **Frente a la zona inundable oficial T100 del SNCZI:** AUC = 0,92 en toda la cuenca y 0,87 en un corredor de 1 km alrededor del Alberche. El 76 % de la zona oficial cae en clase media o superior.
- **Sensibilidad de los pesos AHP:** 1000 combinaciones de Monte Carlo, con todos los pesos variando ±20 % a la vez.
  - De media cambia de clase el 2,8 % de las celdas (p95: 5,6 %).
  - El AUC se mantiene entre 0,85 y 0,88.
  - El 73 % de las celdas alta o muy alta conservan esa clase en ≥ 90 % de las combinaciones.
- **Animación frente al método racional:** la simulación da un pico de 109 → 154 m³/s (+42 %) y el racional, 136 → 191 m³/s (+40 %).

<p float="left">
  <img src="figuras/roc.png" width="49%" alt="Curva ROC frente al SNCZI">
  <img src="figuras/sensibilidad.png" width="49%" alt="Sensibilidad de los pesos AHP">
</p>

## El visor (`docs/`)
Es una web estática hecha con Leaflet, sin servidor ni base de datos. Permite:
- comparar con un deslizador la susceptibilidad y la vegetación (Sentinel-2 en falso color infrarrojo) antes y después del incendio;
- ver la severidad del incendio y el aumento de la escorrentía en los cauces;
- ver la **prioridad de actuación** por subcuencas, con una ficha para cada una (qué genera, qué hay aguas abajo y qué medidas convienen) y los cruces a revisar;
- superponer las zonas inundables oficiales del SNCZI (WMS de IDEE);
- seguir la **animación**, en la que cada partícula equivale a 100 m³ de agua que el suelo no puede absorber. Las partículas bajan por la red de flujo en tiempo real y el hidrograma de Navaluenga se va dibujando a la vez.

## Limitaciones
1. **No es un modelo hidráulico:** no calcula calados ni velocidades del agua en el cauce.
2. **Cuenca incompleta:** el MDT solo cubre la hoja 0556, así que el caudal de Navaluenga solo incluye lo que aporta la intercuenca piloto.
3. **β cerca del límite entre regiones:** la cuenca está cerca del límite entre las regiones 31 y 24. Con la 24, el caudal T100 sería de 102 → 156 m³/s.
4. **Grupos de suelo:** SoilGrids no recoge los suelos poco profundos sobre granito.
5. **Factores de reducción de P₀:** los factores por severidad son un criterio propio.
6. **Priorización:** los pesos y los umbrales son un criterio propio. Faltan el inventario oficial de obras de drenaje y las captaciones de agua, y una priorización real necesita visita de campo.

## Cómo reproducirlo
- **Software:** QGIS 3.44 (con GRASS), GDAL, numpy y matplotlib.
- **Scripts:** cada uno tiene un bloque **CONFIGURACIÓN** con sus rutas y parámetros.
- **Sin abrir QGIS:** `qgis\ejecutar_sin_qgis.bat NN_script.py`.
- **Datos de partida:** no están en el repositorio por su tamaño, pero todos son públicos (IGN, ESA, ISRIC, Copernicus).

## Licencias y atribución
- Obra derivada de MDT05-cob1 2008-2015 CC-BY 4.0 scne.es.
- PNOA © IGN.
- Copernicus Sentinel-2 (ESA).
- ESA WorldCover 2021 (CC-BY 4.0).
- SoilGrids © ISRIC (CC-BY 4.0).
- SNCZI © MITECO.
- Edificios: Dirección General del Catastro (INSPIRE).
- © OpenStreetMap (ODbL).
- Norma 5.2-IC (Orden FOM/298/2016).
