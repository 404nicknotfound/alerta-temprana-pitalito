# Publicar el widget en bomberospitalito.org.co (Joomla 6 + Cassiopeia Extended)

Sigue el mismo patrón "a prueba de TinyMCE" que el resto del sitio: el HTML del
módulo solo tiene etiquetas simples con clases y atributos `data-`, y todo lo que se
dibuja lo hace JavaScript desde `user.js`.

## 1. CSS
Copie el contenido de `docs/assets/riesgo.css` (bloque `/* >>RIESGO */ … /* <<RIESGO */`)
al final de `media/templates/site/cassiopeia_extended/css/user.css`.

## 2. JavaScript
Copie el contenido de `docs/assets/riesgo.js` (bloque `/* >>RIESGO */ … /* <<RIESGO */`)
al final de `media/templates/site/cassiopeia_extended/js/user.js`. Se ejecuta solo:
no hay que llamarlo desde `iniciar()`. Si algún día se actualiza, se reemplaza el bloque
completo entre las marcas.

El mapa usa el Leaflet que ya está en el servidor (`/media/bp/leaflet/`). Si estuviera en
otra carpeta, agregue `data-leaflet="/ruta/"` al `<section>`.

## 3. Módulo
1. Contenido → Módulos del sitio → Nuevo → **Personalizado**.
2. Título: "Riesgo de incendios y crecientes" (sin mostrar título).
3. Pulse **Alternar editor** y pegue `modulo-riesgo.html`. Cambie `TU-USUARIO` (dos
   veces) por su usuario de GitHub.
4. Posición: `main-top` (o insértelo en un artículo con `{loadmoduleid N}`).
5. Asignación: solo en la página nueva del menú (por ejemplo *Dpto. Operativo → Riesgo de
   incendios y crecientes*).

## 4. Caché
Sistema → Limpiar caché → `_media_version` (como con los otros cambios de `user.css` y
`user.js`), y recargue con Ctrl+F5.

## 5. Comprobar
- La página muestra "Actualizado … (hace N horas)" con menos de 3–4 horas de antigüedad.
- No aparece el recuadro amarillo "Datos de demostración" (si aparece, todavía no ha
  corrido la primera actualización automática en GitHub).
- En el celular, el mapa queda arriba y la lista debajo.

Si el sitio tiene activada una política de seguridad de contenido (CSP) en el plugin
*Sistema - Cabeceras HTTP*, agregue `https://TU-USUARIO.github.io` a `connect-src` y
`https://tile.openstreetmap.org` a `img-src`.
