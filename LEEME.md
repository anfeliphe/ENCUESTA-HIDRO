# Encuesta de campo HIDRO

Aplicación independiente para levantar información frente al predio desde el celular. Tiene su propia dirección, sus propias claves y una tabla de visitas. Puede publicarse desde un repositorio que controle tu equipo, sin acceso al GitHub del desarrollador de HIDRO.

## Publicar en Render

1. Descomprime el paquete. Crea un repositorio para la encuesta en tu cuenta de GitHub y sube los archivos. En la raíz deben quedar `render.yaml`, `requirements.txt`, `app.py` y la carpeta `static`.
2. Prepara una base PostgreSQL persistente para la encuesta. Si la creas en Render, elige una región disponible para el servicio web y copia su dirección interna de conexión. Revisa el plan y la vigencia de la base antes de usarla para visitas reales.
3. En Render, abre **New → Blueprint**, conecta ese repositorio y selecciona la rama donde subiste los archivos. El Blueprint define un servicio web y solicita tres valores. Si la base está en Render, elige para el servicio la misma región que la base. Si necesitas seleccionar explícitamente la región, usa **New → Web Service** con los ajustes de la tabla inferior.
4. Configura las tres variables y despliega. Abre la URL HTTPS que Render asigne al nuevo servicio. Comparte la raíz con las brigadas y reserva la ruta `/revision` para coordinación.
5. Antes de la primera jornada, completa una visita de prueba desde un celular, comprueba la precisión frente a una fachada y abre la foto en revisión. Conserva los respaldos de la base según el plan de tu equipo. Las fotos y respuestas se guardan juntas en PostgreSQL.

| Variable | Valor |
|---|---|
| DATABASE_URL | Dirección de la base PostgreSQL de la encuesta. El usuario de base de datos necesita permiso para crear la tabla en el primer arranque. |
| CLAVE_CAMPO | Clave de las brigadas, de al menos 16 caracteres. Usa una cadena aleatoria de letras y números. |
| CLAVE_REVISION | Otra clave aleatoria de al menos 16 caracteres, solo para coordinación. Permite consultar todas las visitas y fotos. |

### Ajustes para crear el servicio web manualmente

| Ajuste | Valor |
|---|---|
| Tipo | Web Service |
| Lenguaje | Python 3.11 o posterior |
| Root Directory | Vacío si los archivos están en la raíz |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/salud` |
| Variables | Las tres de la tabla anterior |

## Trabajo en campo

- **Predio.** Digita el identificador exacto de HIDRO si lo conoces. Si lo dejas vacío, la encuesta asigna un código propio al guardar. Registra la brigada, el municipio, el barrio o sector, la dirección o referencia y el uso. La actividad observada es opcional.
- **Ubicación.** Frente a la entrada, pulsa **Capturar ubicación** y concede el permiso de ubicación precisa. El formulario solicita una lectura nueva y muestra latitud, longitud, hora y margen estimado. Admite lecturas de hasta 20 metros con antigüedad máxima de 15 minutos al enviar. Este umbral es un criterio de operación para el piloto. Si la señal es insuficiente, vuelve a capturar desde un punto despejado junto al acceso.
- **Fachada.** Registra pisos visibles, material o acabado, estado y una descripción que permita reconocer el inmueble. Adjunta una fotografía tomada con el teléfono o elegida de la galería. Puedes revisar y reemplazar la imagen antes del envío.
- **Servicio de agua.** Registra disponibilidad de agua de red, medidor, tanque y cajilla. Puedes marcar **Sin información**. Si recibe agua de red, puedes anotar las horas diarias. Habitantes y observaciones también son opcionales.
- **Guardar.** Introduce la clave de campo. La confirmación muestra el código de predio, el de la visita y la hora de recepción. Si falla la conexión, mantén la pestaña abierta y usa **Reintentar envío**. Recargar o cerrar la página antes de confirmar descarta las respuestas en pantalla. Una nueva visita al mismo código genera otra ficha de campo.

## Consultar las visitas y pasar datos a HIDRO

En `/revision` ingresa la clave de coordinación. Busca por código exacto o deja el filtro vacío. Abre una visita para ver todas las respuestas y la foto. La consulta presenta 25 visitas por página, de más reciente a más antigua.

**Descargar CSV para HIDRO** genera una fila en el formato de censo de la versión del proyecto con las tablas EAAB. Transfiere identificación, fecha, ubicación, uso, actividad, habitantes y servicio de agua. La foto, el margen de precisión y la descripción completa de la fachada se consultan en la aplicación de campo. El CSV se genera si agua, medidor, tanque y cajilla tienen respuestas Sí/No, tal como exige el importador actual. Una respuesta desconocida sí permite guardar la visita.

Para incorporar una visita, carga el CSV en la importación de censo de HIDRO y revisa la vista previa. Si el código ya tiene ficha, el importador puede sustituir sus campos, incluidos campos que la encuesta dejó vacíos. Para una visita de seguimiento, puedes conservarla en esta aplicación y actualizar únicamente los datos confirmados en la ficha principal de HIDRO.

## Prueba local

Requiere Python 3.11 o posterior. Desde la raíz del proyecto, en bash:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=sqlite:///./visitas-local.db
export CLAVE_CAMPO="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export CLAVE_REVISION="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
uvicorn app:app --reload
```

Abre `http://localhost:8000` en ese equipo. Para consultar las claves generadas en tu propia terminal, usa `printenv CLAVE_CAMPO` o `printenv CLAVE_REVISION`. En un celular utiliza la URL HTTPS del servicio publicado. Para ejecutar las pruebas, instala `httpx` en el entorno y ejecuta `python -m unittest discover -s tests -v`.

Documentación de referencia: [Blueprints de Render](https://render.com/docs/blueprint-spec), [conexiones a PostgreSQL](https://render.com/docs/postgresql-creating-connecting) y [captura de ubicación en el navegador](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation/watchPosition).
