# Alerta temprana de incendios forestales y crecientes · Pitalito, Huila

[![Pruebas](https://github.com/404NickNotFound/alerta-temprana-pitalito/actions/workflows/pruebas.yml/badge.svg)](https://github.com/404NickNotFound/alerta-temprana-pitalito/actions/workflows/pruebas.yml)
[![Actualizar riesgo](https://github.com/404NickNotFound/alerta-temprana-pitalito/actions/workflows/actualizar.yml/badge.svg)](https://github.com/404NickNotFound/alerta-temprana-pitalito/actions/workflows/actualizar.yml)

Sistema automático que calcula, cada tres horas, el **riesgo indicativo de incendios de la
cobertura vegetal y de crecientes súbitas** para el casco urbano, los ocho corregimientos y
la cuenca del río Guarapas en Pitalito (Huila, Colombia), y lo publica en el sitio web del
[Cuerpo de Bomberos Voluntarios de Pitalito](https://bomberospitalito.org.co/).

**Demo:** https://404NickNotFound.github.io/alerta-temprana-pitalito/

![Widget de riesgo](docs/captura.png)

## El problema

El Valle de Laboyos tiene dos temporadas muy marcadas: los veranos traen quemas que se salen
de control y los inviernos traen crecientes del Guarapas y de las quebradas. Los bomberos
reaccionan cuando llega la llamada. Este proyecto busca que puedan **anticiparse uno a tres
días**: ubicar recursos, programar campañas de prevención y avisar a la comunidad de las
veredas con más riesgo.

## Cómo funciona

```mermaid
flowchart LR
  A["Open-Meteo<br/>pronóstico horario<br/>+ 92 días previos"] --> B["GitHub Actions<br/>cada 3 horas"]
  B --> C["Motor en Python<br/>FWI + crecientes"]
  C --> D["riesgo.json<br/>GitHub Pages"]
  D --> E["Módulo Joomla<br/>bomberospitalito.org.co"]
  F["NASA FIRMS<br/>focos de calor"] --> G["Fase 2: modelo<br/>de probabilidad"]
  H["Registros de<br/>los bomberos"] --> G
  G -- "solo si supera al FWI" --> C
```

1. **Datos.** Una sola petición a Open-Meteo trae temperatura, humedad, viento y lluvia
   horarios para 13 puntos (zonas + cuenca alta del Guarapas en Palestina).
2. **Incendios.** Índice meteorológico canadiense de peligro de incendio
   ([FWI, Van Wagner 1987]([https://cfs.nrcan.gc.ca/publications?id=19927](https://ostrnrcan-dostrncan.canada.ca/entities/publication/d96e56aa-e836-4394-ba29-3afe91c3aa6c))), el mismo que usan
   GWIS y EFFIS. Se calcula con los valores de las 12:00 y la lluvia de mediodía a mediodía;
   los 92 días previos estabilizan los códigos de humedad (el de sequía tiene memoria larga).
3. **Crecientes.** Lluvia del día y de tres días promediada sobre la cuenca de cada río o
   quebrada, más el **índice de precipitación antecedente** (30 días, k = 0,9), que mide qué
   tan saturado está el suelo. Con el suelo saturado, el mismo aguacero sube un nivel.
4. **Niveles.** Cuatro niveles (bajo, moderado, alto, muy alto) con umbrales calibrados con
   la climatología de cada punto (percentiles 75/90/97 para el FWI y 95/99/99,5 para la lluvia),
   con pisos absolutos para no exagerar en zonas casi siempre húmedas.
5. **Publicación.** El JSON se publica en GitHub Pages y un módulo de Joomla lo dibuja con un
   mapa Leaflet, la lista de zonas ordenada por riesgo y recomendaciones para el público.

Si Open-Meteo falla, no se publica nada nuevo: el sitio sigue mostrando la última versión
buena e indica su antigüedad; después de 36 horas oculta los niveles y remite al IDEAM.

## Validación

- **FWI:** reproduce la tabla de prueba de Van Wagner y Pickett (1985) y coincide con la
  implementación independiente de [`xclim`](https://xclim.readthedocs.io/) con diferencias
  menores a 10⁻¹³ en FFMC, DMC, ISI y FWI (en latitud ecuatorial el DC difiere un poco porque
  xclim usa un factor de 1,39 y `cffdrs`, la referencia canadiense, usa 1,4).
- **Pipeline:** 18 pruebas automáticas (`pytest`), incluida una que comprueba que una caída
  de Open-Meteo no sobrescribe el último JSON publicado.

## Fase 2: aprendizaje automático

`scripts/entrenar_modelo.py` construye un conjunto de datos día-zona con las mismas
características que usa el pipeline (`src/alerta/modelo.py`) y etiquetas de incendio tomadas
de los focos de calor VIIRS de NASA FIRMS y del registro de emergencias de los bomberos.
Compara, en un periodo de prueba que el entrenamiento nunca ve, tres modelos: solo FWI,
regresión logística y *gradient boosting*. El modelo logístico **solo se aprueba si supera
al FWI** en precisión promedio (+10 %) y AUC (+0,01); si se aprueba, se exporta como JSON y
el pipeline lo aplica sin necesitar scikit-learn.

Hallazgo sobre los datos abiertos: el consolidado de emergencias de la UNGRD en datos.gov.co
solo tiene registros de Pitalito entre 2020 y 2022 (102 eventos: 21 incendios de cobertura
vegetal, 17 crecientes súbitas, 13 inundaciones, 6 avenidas torrenciales) y no se actualiza
desde 2023. Por eso el registro propio de los bomberos es la fuente más valiosa, sobre todo
para las crecientes, que los satélites no ven.

## Limitaciones

- Los modelos meteorológicos tienen celdas de 9 a 25 km: no resuelven bien los aguaceros
  convectivos de una sola microcuenca. El índice indica condiciones, no predice eventos puntuales.
- El FWI se desarrolló para bosques canadienses; por eso los umbrales se calibran localmente
  y la fase 2 lo contrasta con incendios reales.
- Todavía no incluye factores estáticos (cobertura vegetal, pendiente, cercanía a vías), que
  explican buena parte de dónde ocurren los incendios.
- Las cuencas de `config/zonas.json` son aproximadas y deben validarse con los bomberos.

## Uso local

```bash
python -m venv .venv && source .venv/bin/activate      # en Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -q
PYTHONPATH=src python -m alerta.pipeline --demo        # datos sintéticos, sin internet
PYTHONPATH=src python -m alerta.pipeline               # pronóstico real
python -m http.server -d docs 8000                     # abrir http://localhost:8000
```

## Estructura

```
config/zonas.json           puntos, tipos y cuencas
config/umbrales.json        umbrales calibrados (lo genera el flujo "Calibrar umbrales")
src/alerta/fwi.py           sistema FWI canadiense
src/alerta/crecientes.py    indicadores de lluvia y suelo saturado
src/alerta/niveles.py       niveles, umbrales y recomendaciones
src/alerta/pipeline.py      genera docs/data/riesgo.json
src/alerta/modelo.py        características y modelo de la fase 2
scripts/                    calibración, descargas (FIRMS, UNGRD) y entrenamiento
docs/                       GitHub Pages: demo, widget (assets/) y datos (data/)
web/joomla/                 módulo e instrucciones para el sitio de los bomberos
.github/workflows/          actualización cada 3 h, pruebas y calibración
```

## Fuentes y licencias

- Meteorología: [Weather data by Open-Meteo.com](https://open-meteo.com/), CC BY 4.0, uso no comercial.
- Focos de calor: [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/) (datos abiertos de la NASA).
- Emergencias: UNGRD, [datos.gov.co](https://www.datos.gov.co/) (conjunto `wwkg-r6te`).
- Ubicación de centros poblados: DANE y © colaboradores de OpenStreetMap.
- Código: licencia MIT.

## Aviso

Este sistema entrega un **riesgo indicativo** calculado automáticamente. No reemplaza las
alertas oficiales del IDEAM ni las instrucciones del Consejo Municipal de Gestión del Riesgo
de Desastres (Ley 1523 de 2012). 

---

Desarrollado por [Andrés Felipe Aguirre Garzón](https://www.linkedin.com/in/andresaguirregarzon/)
para el Cuerpo de Bomberos Voluntarios de Pitalito.
