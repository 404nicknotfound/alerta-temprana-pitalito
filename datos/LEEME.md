# Datos de entrenamiento y evaluación

| Archivo | De dónde sale | Se sube al repositorio |
|---|---|---|
| `firms_pitalito.csv` | `scripts/descargar_firms.py` (NASA FIRMS, necesita `FIRMS_MAP_KEY`) | Sí (datos públicos de la NASA) |
| `ungrd_pitalito.csv` | `scripts/descargar_ungrd.py` (datos.gov.co) | Opcional |
| `registros_bomberos.csv` | Bitácora de los bomberos, con el formato de `plantilla_registro_emergencias.csv` | **Solo si la directiva lo autoriza** |

## Registro de emergencias de los bomberos

Es la fuente más valiosa del proyecto: es la única que dice qué pasó, cuándo y en qué
corregimiento, sobre todo para las crecientes (los satélites no las ven).

Columnas:

- `fecha` (AAAA-MM-DD) y `hora` (HH:MM, hora local) del inicio del evento, no del reporte.
- `tipo`: `incendio_forestal`, `creciente`, `inundacion`, `avenida_torrencial`, `deslizamiento`, `otro`.
- `zona`: el `id` de la zona en `config/zonas.json` (por ejemplo `regueros`, `guarapas_urbano`).
- `vereda_o_barrio`, `lat`, `lon`, `area_afectada_ha`: opcionales, pero mejoran mucho el análisis.
- `observacion`: una frase técnica corta.

**Protección de datos personales (Ley 1581 de 2012):** el archivo no debe tener nombres,
documentos, teléfonos ni direcciones exactas de viviendas. Si se necesita la ubicación, use
coordenadas redondeadas a 3 decimales (unos 100 m) o solo la vereda.
