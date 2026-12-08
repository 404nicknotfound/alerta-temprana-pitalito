/* >>RIESGO — Widget de riesgo de incendios forestales y crecientes (Bomberos Voluntarios de Pitalito)
 *
 * Cómo se usa: en la página tiene que existir un contenedor
 *   <section class="bp-riesgo" data-fuente="URL del riesgo.json"> … </section>
 * Atributos opcionales del contenedor:
 *   data-leaflet      carpeta con leaflet.js y leaflet.css (por defecto /media/bp/leaflet/)
 *   data-metodologia  enlace "¿Cómo se calcula?" (repositorio de GitHub)
 * data-fuente también acepta "#id" de un <script type="application/json"> en la misma página.
 * Todo el contenido lo genera este script, así que el HTML del módulo sobrevive a TinyMCE.
 */
(function () {
  'use strict';

  var HORAS_AVISO = 12;   // desde aquí se avisa que la actualización está retrasada
  var HORAS_OCULTAR = 36; // desde aquí no se muestran niveles
  var AMENAZAS = {
    incendio: { titulo: 'Incendios forestales', corto: 'Incendios' },
    creciente: { titulo: 'Crecientes e inundaciones', corto: 'Crecientes' }
  };
  var ICONOS = {
    incendio: '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2c.6 3.1-1 5-2.6 6.8C7.7 10.7 6 12.6 6 15.5A6 6 0 0 0 18 15.5c0-2.6-1.3-4.5-2.6-6 .1 1.6-.5 2.9-1.7 3.6.4-3.8-.4-8-1.7-11.1zM12 20a3 3 0 0 1-3-3c0-1.6 1-2.6 2-3.7.2 1.2.9 2 1.9 2.4.1-.9.5-1.6 1-2.2.6.8 1.1 1.8 1.1 3A3 3 0 0 1 12 20z"/></svg>',
    creciente: '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2.5S5.5 9.6 5.5 14a6.5 6.5 0 0 0 13 0C18.5 9.6 12 2.5 12 2.5zm0 17a5 5 0 0 1-5-5c0-.6.1-1.2.4-1.9.6 2.6 2.5 4.4 5.1 4.9-.2.6-.3 1.3-.5 2z"/></svg>'
  };
  var numero = new Intl.NumberFormat('es-CO', { maximumFractionDigits: 1 });
  var cada = function (lista, fn) { Array.prototype.forEach.call(lista, fn); };

  function esc(t) {
    return String(t == null ? '' : t).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function hoyEn(zona) {
    // "AAAA-MM-DD" en la zona horaria del municipio, sin importar dónde esté el visitante
    return new Intl.DateTimeFormat('en-CA', { timeZone: zona, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  }

  function etiquetaDia(fecha, hoy) {
    var d = new Date(fecha + 'T12:00:00');
    var corto = new Intl.DateTimeFormat('es-CO', { day: 'numeric', month: 'short' }).format(d).replace('.', '');
    var dif = Math.round((d - new Date(hoy + 'T12:00:00')) / 864e5);
    var nombre = dif === 0 ? 'Hoy' : dif === 1 ? 'Mañana' : new Intl.DateTimeFormat('es-CO', { weekday: 'long' }).format(d);
    return { nombre: nombre.charAt(0).toUpperCase() + nombre.slice(1), fecha: corto };
  }

  function haceCuanto(horas) {
    if (horas < 1) return 'hace menos de una hora';
    if (horas < 24) { var h = Math.round(horas); return 'hace ' + h + (h === 1 ? ' hora' : ' horas'); }
    var d = Math.round(horas / 24);
    return 'hace ' + d + (d === 1 ? ' día' : ' días');
  }

  function chip(datos, nivel) {
    if (!nivel) return '<span class="bp-riesgo__chip bp-riesgo__chip--0">Sin dato</span>';
    return '<span class="bp-riesgo__chip bp-riesgo__chip--' + nivel + '"><span class="bp-riesgo__punto" aria-hidden="true"></span>' +
      esc(datos.niveles[nivel].etiqueta) + '</span>';
  }

  function detalle(amenaza, d) {
    if (!d) return 'Sin datos para este día.';
    var partes = amenaza === 'incendio'
      ? ['Índice FWI ' + numero.format(d.fwi), d.dias_sin_lluvia + (d.dias_sin_lluvia === 1 ? ' día' : ' días') + ' sin lluvia']
      : ['Lluvia del día ' + numero.format(d.lluvia_24h) + ' mm', 'en 3 días ' + numero.format(d.lluvia_72h) + ' mm'];
    return partes.join(' · ');
  }

  function cargarLeaflet(base, listo) {
    if (window.L) return listo(true);
    var css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = base + 'leaflet.css';
    document.head.appendChild(css);
    var js = document.createElement('script');
    js.src = base + 'leaflet.js';
    js.onload = function () { listo(!!window.L); };
    js.onerror = function () { listo(false); };
    document.head.appendChild(js);
  }

  function obtenerDatos(fuente) {
    if (fuente.charAt(0) === '#') {
      var nodo = document.querySelector(fuente);
      return nodo ? Promise.resolve(JSON.parse(nodo.textContent)) : Promise.reject(new Error('sin datos'));
    }
    // ?v= cambia cada 10 minutos para que ningún caché sirva una copia vieja
    var url = fuente + (fuente.indexOf('?') < 0 ? '?' : '&') + 'v=' + Math.floor(Date.now() / 6e5);
    return fetch(url, { cache: 'no-store' }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  function iniciar(caja) {
    if (caja.getAttribute('data-iniciado')) return;
    caja.setAttribute('data-iniciado', '1');
    var app = caja.querySelector('.bp-riesgo__app') || caja;
    var fuente = caja.getAttribute('data-fuente');
    var baseLeaflet = caja.getAttribute('data-leaflet') || '/media/bp/leaflet/';
    var urlMetodo = caja.getAttribute('data-metodologia');
    var estado = { amenaza: 'incendio', dia: 0, dias: [] };
    var datos = null, mapa = null, capa = null, marcadores = {};

    if (!fuente) {
      app.innerHTML = '<p class="bp-riesgo__error">Falta configurar la fuente de datos (data-fuente).</p>';
      return;
    }

    obtenerDatos(fuente).then(function (json) {
      datos = json;
      var horas = (Date.now() - new Date(datos.generado).getTime()) / 36e5;
      // Datos de demostración o instantáneas: se muestran completos, sin importar su antigüedad
      var fija = !!(datos.demo || datos.instantanea);
      var hoy = fija ? datos.fechas[0] : hoyEn(datos.zona_horaria || 'America/Bogota');
      estado.dias = datos.fechas.map(function (f, i) { return f >= hoy ? i : -1; }).filter(function (i) { return i >= 0; });
      if (!fija && (horas > HORAS_OCULTAR || !estado.dias.length)) {
        app.innerHTML = '<p class="bp-riesgo__error">El pronóstico no se ha podido actualizar desde ' +
          esc(haceCuanto(horas)) + '. Mientras tanto consulte los boletines del ' +
          '<a href="https://www.ideam.gov.co/" target="_blank" rel="noopener">IDEAM</a>.</p>';
        return;
      }
      estado.dia = estado.dias[0];
      pintar(fija ? null : horas, hoy);
      cargarLeaflet(baseLeaflet, function (ok) {
        var div = app.querySelector('.bp-riesgo__mapa');
        if (!ok) { div.hidden = true; return; }
        crearMapa(div);
      });
    }).catch(function () {
      app.innerHTML = '<p class="bp-riesgo__error">No fue posible cargar el pronóstico en este momento. ' +
        'Intente más tarde o consulte los boletines del <a href="https://www.ideam.gov.co/" target="_blank" rel="noopener">IDEAM</a>.</p>';
    });

    function zonasDe(amenaza) {
      return datos.zonas.filter(function (z) { return z[amenaza]; });
    }

    function nivelMax(amenaza, i) {
      var r = datos.resumen[amenaza][i];
      return r && r.nivel_max;
    }

    // Estructura fija: se pinta una sola vez. Lo que cambia con las pestañas lo hace actualizar().
    function pintar(horas, hoy) {
      var hora = new Intl.DateTimeFormat('es-CO', { timeZone: datos.zona_horaria, dateStyle: 'medium', timeStyle: 'short' })
        .format(new Date(datos.generado));
      var html = '';
      if (datos.demo) {
        html += '<p class="bp-riesgo__demo"><strong>Datos de demostración.</strong> Este ejemplo usa un escenario inventado, no el pronóstico real.</p>';
      } else if (datos.instantanea) {
        html += '<p class="bp-riesgo__demo"><strong>Instantánea:</strong> pronóstico real calculado el ' + esc(hora) +
          ' · En el sitio en funcionamiento se actualiza cada 3 horas</p>';
      }
      html += horas === null
        ? (datos.instantanea ? '' : '<p class="bp-riesgo__meta">Generado ' + esc(hora) + '</p>')
        : '<p class="bp-riesgo__meta">Actualizado ' + esc(hora) + ' (' + esc(haceCuanto(horas)) + ')' +
          (horas > HORAS_AVISO ? ' · <strong>la actualización automática está retrasada</strong>' : '') + '</p>';

      html += '<div class="bp-riesgo__amenazas" role="tablist" aria-label="Tipo de riesgo">';
      Object.keys(AMENAZAS).forEach(function (a) {
        html += '<button type="button" role="tab" class="bp-riesgo__amenaza" data-amenaza="' + a + '">' +
          '<span class="bp-riesgo__icono bp-riesgo__icono--' + a + '">' + ICONOS[a] + '</span>' +
          '<span class="bp-riesgo__amenaza-txt"><span class="bp-riesgo__amenaza-titulo">' + esc(AMENAZAS[a].titulo) + '</span>' +
          '<span class="bp-riesgo__amenaza-nivel">Hoy, nivel más alto ' + chip(datos, nivelMax(a, estado.dias[0])) + '</span></span></button>';
      });
      html += '</div><div class="bp-riesgo__dias" role="tablist" aria-label="Día del pronóstico">';
      estado.dias.forEach(function (i) {
        var e = etiquetaDia(datos.fechas[i], hoy);
        html += '<button type="button" role="tab" class="bp-riesgo__dia" data-dia="' + i + '">' +
          '<span class="bp-riesgo__dia-nombre">' + esc(e.nombre) + '</span><span class="bp-riesgo__dia-fecha">' + esc(e.fecha) + '</span>' +
          '<span class="bp-riesgo__dia-nivel" aria-hidden="true"></span></button>';
      });
      html += '</div>' +
        '<div class="bp-riesgo__cuerpo"><div class="bp-riesgo__mapa" role="img" aria-label="Mapa de Pitalito con el nivel de riesgo de cada zona"></div>' +
        '<ol class="bp-riesgo__lista" aria-live="polite"></ol></div>' +
        '<div class="bp-riesgo__reco" hidden></div>';

      html += '<ul class="bp-riesgo__leyenda" aria-label="Niveles de riesgo">';
      Object.keys(datos.niveles).forEach(function (n) { html += '<li>' + chip(datos, n) + '</li>'; });
      html += '</ul>';

      html += '<details class="bp-riesgo__como"><summary>¿Cómo se calcula?</summary>' +
        '<p><strong>Incendios:</strong> ' + esc(datos.metodologia.incendio) + '</p>' +
        '<p><strong>Crecientes:</strong> ' + esc(datos.metodologia.creciente) + '</p>' +
        '<p><strong>Umbrales:</strong> ' + esc(datos.metodologia.umbrales) + ' <span class="bp-riesgo__calib"></span></p>' +
        (urlMetodo ? '<p><a href="' + esc(urlMetodo) + '" target="_blank" rel="noopener">Ver la metodología y el código fuente</a></p>' : '') +
        '</details>' +
        '<p class="bp-riesgo__fuente">Datos meteorológicos: <a href="https://open-meteo.com/" target="_blank" rel="noopener">Weather data by Open-Meteo.com</a> (CC BY 4.0). ' +
        'Mapa: © colaboradores de OpenStreetMap.</p>';

      app.innerHTML = html;
      conectar();
      actualizar();
    }

    function actualizar() {
      var a = estado.amenaza, i = estado.dia;
      cada(app.querySelectorAll('[data-amenaza]'), function (b) {
        var sel = b.getAttribute('data-amenaza') === a;
        b.setAttribute('aria-selected', sel);
        b.tabIndex = sel ? 0 : -1;
      });
      cada(app.querySelectorAll('[data-dia]'), function (b) {
        var d = +b.getAttribute('data-dia');
        b.setAttribute('aria-selected', d === i);
        b.tabIndex = d === i ? 0 : -1;
        b.querySelector('.bp-riesgo__dia-nivel').className = 'bp-riesgo__dia-nivel bp-riesgo__dia-nivel--' + (nivelMax(a, d) || 0);
      });

      app.querySelector('.bp-riesgo__lista').innerHTML = zonasDe(a)
        .map(function (z) { return { z: z, d: z[a].dias[i] }; })
        .sort(function (x, y) {
          return ((y.d && y.d.nivel) || 0) - ((x.d && x.d.nivel) || 0) || x.z.nombre.localeCompare(y.z.nombre, 'es');
        })
        .map(function (o) {
          var n = (o.d && o.d.nivel) || 0;
          var motivos = o.d && o.d.motivos && o.d.motivos.length
            ? '<span class="bp-riesgo__motivos">' + esc(o.d.motivos.slice(0, 2).join('; ')) + '</span>' : '';
          return '<li><button type="button" class="bp-riesgo__zona bp-riesgo__zona--' + n + '" data-id="' + esc(o.z.id) + '">' +
            '<span class="bp-riesgo__zona-fila"><span class="bp-riesgo__zona-nombre">' + esc(o.z.nombre) + '</span>' + chip(datos, n) + '</span>' +
            '<span class="bp-riesgo__zona-detalle">' + esc(detalle(a, o.d)) + '</span>' + motivos + '</button></li>';
        }).join('');

      var max = nivelMax(a, i), reco = app.querySelector('.bp-riesgo__reco');
      reco.hidden = !max;
      if (max) {
        reco.className = 'bp-riesgo__reco bp-riesgo__reco--' + max;
        reco.innerHTML = '<p class="bp-riesgo__reco-titulo">Recomendación para la zona de mayor riesgo ' + chip(datos, max) + '</p>' +
          '<p>' + esc(datos.recomendaciones[a][max]) + '</p>';
      }
      var calibrado = zonasDe(a).every(function (z) { return z[a].calibrado; });
      app.querySelector('.bp-riesgo__calib').textContent = calibrado ? '' : 'En este momento se usan umbrales provisionales.';
      actualizarMapa();
    }

    function conectar() {
      cada(app.querySelectorAll('[data-amenaza]'), function (b) {
        b.addEventListener('click', function () { estado.amenaza = b.getAttribute('data-amenaza'); actualizar(); });
      });
      cada(app.querySelectorAll('[data-dia]'), function (b) {
        b.addEventListener('click', function () { estado.dia = +b.getAttribute('data-dia'); actualizar(); });
      });
      app.querySelector('.bp-riesgo__lista').addEventListener('click', function (ev) {
        var b = ev.target.closest('.bp-riesgo__zona');
        var m = b && marcadores[b.getAttribute('data-id')];
        if (m && mapa) { mapa.panTo(m.getLatLng()); m.openPopup(); }
      });
      // Flechas izquierda/derecha entre pestañas (patrón ARIA de pestañas)
      cada(app.querySelectorAll('[role=tablist]'), function (grupo) {
        grupo.addEventListener('keydown', function (ev) {
          if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
          var tabs = Array.prototype.slice.call(grupo.querySelectorAll('[role=tab]'));
          var k = tabs.indexOf(document.activeElement);
          if (k < 0) return;
          ev.preventDefault();
          var sig = tabs[(k + (ev.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
          sig.click();
          sig.focus();
        });
      });
    }

    function crearMapa(div) {
      var osm = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
      mapa = window.L.map(div, { scrollWheelZoom: false });
      mapa.attributionControl.setPrefix('<a href="https://leafletjs.com/" target="_blank" rel="noopener">Leaflet</a>');
      if (caja.getAttribute('data-teselas') === 'no') {
        // sin imágenes de fondo (p. ej. donde no se permiten imágenes remotas): solo la capa vectorial
        div.className += ' bp-riesgo__mapa--vectorial';
        mapa.attributionControl.addAttribution(osm);
      } else {
        window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 17, attribution: osm }).addTo(mapa);
      }
      // Capa base opcional: límite municipal y ríos (GeoJSON con properties.tipo = "limite" | "rio")
      var base = caja.getAttribute('data-capa-base');
      if (base) {
        obtenerDatos(base).then(function (geo) {
          window.L.geoJSON(geo, {
            interactive: false,
            style: function (f) {
              return f.properties.tipo === 'rio'
                ? { color: '#1565C0', weight: 3, opacity: 0.75 }
                : { color: '#03213D', weight: 1.5, dashArray: '6 4', fillColor: '#03213D', fillOpacity: 0.04 };
            }
          }).addTo(mapa).bringToBack();
        }).catch(function () { /* el mapa funciona igual sin la capa base */ });
      }
      capa = window.L.layerGroup().addTo(mapa);
      mapa.fitBounds(datos.zonas.map(function (z) { return [z.lat, z.lon]; }), { padding: [26, 26] });
      actualizarMapa();
    }

    function actualizarMapa() {
      if (!capa) return;
      capa.clearLayers();
      marcadores = {};
      var a = estado.amenaza, i = estado.dia;
      zonasDe(a).forEach(function (z) {
        var d = z[a].dias[i], n = (d && d.nivel) || 0, rio = z.tipo === 'rio', lado = rio ? 24 : 30;
        var icono = window.L.divIcon({
          className: 'bp-riesgo__pin',
          html: '<span class="bp-riesgo__pin-gota bp-riesgo__pin-gota--' + n + (rio ? ' bp-riesgo__pin-gota--rio' : '') + '">' +
            (n || '–') + '</span>',
          iconSize: [lado, lado],
          iconAnchor: [lado / 2, lado / 2],
          popupAnchor: [0, -lado / 2]
        });
        var extra = z.tipo === 'rio' && z[a].cuenca
          ? '<br><small>Lluvia promedio de: ' + esc(z[a].cuenca.join(', ')) + '</small>' : '';
        // el de mayor riesgo queda encima cuando varios puntos están muy cerca (casco urbano)
        marcadores[z.id] = window.L.marker([z.lat, z.lon], { icon: icono, title: z.nombre, alt: z.nombre, riseOnHover: true, zIndexOffset: n * 1000 })
          .bindPopup('<strong>' + esc(z.nombre) + '</strong><br>' + chip(datos, n) + '<br>' + esc(detalle(a, d)) + extra)
          .addTo(capa);
      });
    }
  }

  function riesgoBomberos() {
    cada(document.querySelectorAll('.bp-riesgo'), iniciar);
  }

  window.riesgoBomberos = riesgoBomberos;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', riesgoBomberos);
  else riesgoBomberos();
})();
/* <<RIESGO */
