# API web de Homebird

El servicio escucha en el bucle local IPv4. Con Homebird en marcha, `homebird open` abre el navegador del Mac. Para otro dispositivo configura `web.origin` y un proxy HTTPS privado que conserve Host y Origin. La página de prueba solo permite vincular y enviar texto. La API ofrece el resto.

## Transporte y errores comunes

Todas las rutas de la tabla son exactas, sin parámetros de consulta. Sustituye los nombres entre llaves por identificadores. En las tablas, — indica ausencia de cuerpo y ? indica campo opcional. Se usa JSON UTF-8 y HTTP 200 salvo indicación contraria. Las fechas de caducidad y los instantes de registro son segundos Unix. Las horas de Studio usan ISO 8601.

Cada petición requiere un único Host autorizado. Toda escritura requiere Origin idéntico al origen del Host y `X-Homebird: 1`. Usa `Content-Type: application/json` con los cuerpos y envía la cookie HttpOnly SameSite=Strict (Secure en HTTPS). Solo la página, su script y los intercambios iniciales open y pair son públicos. No registres fragmentos, cookies, códigos ni cuerpos de autenticación.

Los errores HTTP devuelven `{"error":400}` con el número correspondiente. En todas las rutas se aplican 400 para JSON o datos inválidos, 401 para sesión de dispositivo ausente, revocada o caducada, 403 para origen, Host o CSRF incorrectos, 404 para ruta o recurso ausente, 405 para método no permitido, 413 para exceso de tamaño (64 KiB, 12 MiB en mensajes), 415 para formato no admitido, 500 para fallo interno y 503 para cola llena. Se indican los errores específicos en cada grupo.

## Acceso y sesión

| Método y ruta | Cuerpo | Respuesta y errores específicos |
|---|---|---|
| GET / | — | HTML de prueba |
| GET /test.js | — | JavaScript que retira el fragmento antes del POST |
| POST /api/open | `{secret}` | `{id}` y cookie de un año. Solo origen local, 403 si caducó (90 s), se usó o se sustituyó |
| POST /api/pair/code | `{}` | `{code,expires}` sustituye al código anterior y dura 10 minutos |
| POST /api/pair | `{code,name?}` | `{id}` y cookie de un año. 403 si inválido, 429 tras cinco intentos por minuto |
| GET /api/phone | — | Estado del acceso privado con sesión vinculada. Devuelve `{state,restart?,origin?}`. Los estados son `off`, `on` y `check` (revisar Tailscale o la configuración). Ver [iPhone](iphone.md) |
| GET /api/engine | — | `{engine}`: motor que la persona dice usar, o null. Común a todos sus aparatos; solo adapta la interfaz |
| PATCH /api/engine | `{engine}`: chatgpt, claude_cli, ollama, openai o none | Igual que GET |
| GET /api/devices | — | Lista de `{id,name,expires}` de la cuenta |
| DELETE /api/devices/{id} | — | `{}` revoca el dispositivo |
| POST /api/chatgpt/login | `{}` | `{state:"login"}` inicia OAuth en el navegador del Mac. 403 desde HTTPS remoto, 409 si hay otra operación |
| GET /api/chatgpt/status | — | `{state,status}` con estado de operación (idle, login, logout, done, error) y `status` como código de sesión: authorized, login_needed o plan_not_eligible |
| POST /api/chatgpt/logout | `{}` | `{state:"logout"}` inicia revocación y cierre. 409 si hay otra operación. Si termina en error, verifica la desconexión en ChatGPT |

## Conversaciones y avisos

| Método y ruta | Cuerpo | Respuesta y errores específicos |
|---|---|---|
| GET /api/threads | — | Lista de `{id,title,created,client_id,unread}` |
| POST /api/threads | `{title?,client_id?}` | `{id}`. 400 si el cliente no existe, 404 si falta Studio al vincular |
| PATCH /api/threads/{id} | `{title}` | `{}`. 409 en Homebird o durante una respuesta |
| DELETE /api/threads/{id} | — | `{}` borra mensajes e imágenes. Mismos conflictos |
| GET /api/threads/{id}/messages | — | Lista cronológica de `{id,thread,role,text,image,created,interrupted,buttons}`. Marca leído. buttons contiene JSON serializado o null |
| POST /api/threads/{id}/messages | `{text,image?}` | Flujo SSE descrito abajo. 405 en Homebird, 409 si ocupado, 429 por límite diario o presupuesto, 415 si imagen desconocida |
| POST /api/threads/{id}/stop | `{}` | `{}` guarda lo generado con interrupted=1. 409 si no hay generación |
| GET /api/threads/{id}/queue | — | `{parked:false}` o `{parked:true,...uso,choices}`: la petición de ese hilo espera a la cuota (mismos campos que el evento `queued`). Permite mostrarla tras recargar. Se cancela con stop |
| GET /api/images/{nombre} | — | Bytes con tipo image/jpeg, image/png, image/webp o image/heic. Usa el nombre recibido en image |
| GET /api/tasks | — | Lista de tareas programadas con su configuración y estado |
| GET /api/approvals | — | Lista pendiente de `{id,skill,action,preview,payload_hash,expires_at}` |
| POST /api/approvals/{id}/approve | `{hash}` | `{ok,message}`. Usa los 12 primeros caracteres de payload_hash. Si la cuenta, hash, vigencia o estado no coinciden, ok=false |
| POST /api/approvals/{id}/reject | `{}` | `{message}` indica rechazo o ausencia de propuesta propia pendiente |

El hilo 0, Homebird, conserva avisos y solicitudes. El contador de lectura se comparte entre dispositivos. El historial enviado al proveedor incluye los últimos `web.history_messages` mensajes de texto (20 por defecto, de 1 a 200, incluido el actual), el perfil personal y el perfil del cliente como datos separados de las instrucciones. Solo se adjunta la imagen actual, en base64 sin prefijo y hasta 8 MiB decodificados. HEIC y los modelos sin visión producen una explicación sin llamar al modelo.

El flujo `text/event-stream` emite start con `{}`, cero o más delta con `{text}` y done con `{}` o `{interrupted:true}`. Desconectarse permite terminar y guardar. Un fallo emite error con `{code,message}` en lugar de done. Los códigos de proveedor son login_needed (iniciar sesión), plan_limit (límite), plan_not_eligible (plan sin acceso), offline (conexión) y other (resto).

## Studio

Requiere la habilidad studio habilitada (404 si falta). Los cambios explícitos de la cuenta se auditan. Un cliente admite name (obligatorio al crear), handle, activity, tone, language, notes y listas de cadenas avoid, hashtags y examples. Una publicación requiere client_id y type (reel, photo, carousel o story) al crear. Admite idea, script, hook, caption, listas hashtags y media, y planned (fecha y hora local, con desfase si es ambigua, o null). Las lecturas incluyen id y, para publicaciones, status. Identificadores desconocidos en operaciones de datos, campos inválidos y transiciones prohibidas dan 400.

| Método y ruta | Cuerpo | Respuesta y errores específicos |
|---|---|---|
| GET /api/studio/clients | — | Lista de clientes |
| GET /api/studio/clients/{id} | — | Cliente |
| POST /api/studio/clients | Campos del cliente | Cliente creado |
| PATCH /api/studio/clients/{id} | Campos modificados | Cliente actualizado |
| GET /api/studio/posts | — | Lista de publicaciones |
| GET /api/studio/posts/{id} | — | Publicación |
| POST /api/studio/posts | Campos de publicación | Publicación en idea |
| PATCH /api/studio/posts/{id} | Campos modificados salvo client_id y status | Publicación actualizada en idea o draft |
| POST /api/studio/week | `{day,client_id?}` | Publicaciones de lunes a domingo para day en formato AAAA-MM-DD |
| POST /api/studio/gaps | `{days?}` | Clientes sin publicación desde hoy en los próximos 1 a 366 días (7 por defecto) |
| GET /api/studio/posts/{id}/media/{n} | — | Archivo n (desde 0) de `media`, con Range. Solo imágenes jpg/png/webp y vídeo mp4/mov; 404 si no está en la carpeta de medios |
| GET /api/studio/posts/{id}/history | — | Lista cronológica de `{status,changed,reason}` |
| POST /api/studio/posts/{id}/status | `{status,reason?}` | Publicación actualizada. Avanza un paso en idea → draft → ready → client_ok → published. Volver de ready o client_ok a draft exige motivo de hasta 1000 caracteres. published queda cerrado |
| POST /api/studio/posts/{id}/export | `{}` | Propuesta `{id,hash,skill,action,preview,expires_at}`. Solo se copia al aprobar. 400 si faltan directorios válidos o la vista previa supera 3600 caracteres |
| POST /api/studio/model | `{task,client_id,text?}` | `{items:[...]}` con ideas (5), hooks (3), captions (3) o rewrite (1). Un reintento por JSON inválido. Sin guardado automático. HTTP 200 con `{error:codigo}` de proveedor o other si falla la validación final. 429 si se agota el presupuesto o límite diario |

## Vídeo

Todas las rutas requieren la sesión de la cuenta y los controles comunes de Host, Origin y X-Homebird. Solo los bloques usan un cuerpo binario. Las demás escrituras usan JSON con el límite habitual de 64 KiB.

| Método y ruta | Cuerpo | Resultado |
|---|---|---|
| GET /api/video/capabilities | — | Disponibilidad de ffmpeg, ffprobe, whisper y model (booleanos), filters por nombre, font, max_bytes y chunk_bytes |
| GET /api/video | — | Lista de proyectos |
| POST /api/video | `{client_id?,post_id?,language?}` | Proyecto nuevo. El post determina el cliente. Idioma de Whisper de dos o tres letras en minúsculas o `auto` por defecto |
| GET /api/video/{id} | — | Proyecto con estado, progreso y posiciones de subida |
| DELETE /api/video/{id} | — | `{ok:true}`. Elimina proyecto, versiones y carpeta **con los originales**. Devuelve 409 si hay trabajo activo o una subida en curso. Conserva las copias adjuntas a posts |
| POST /api/video/{id}/files | `{size,audio?}` | Reserva lógica de un archivo. Tamaño total en bytes, audio=true para música. El último elemento de files contiene el identificador asignado |
| POST /api/video/{id}/files/{file}/{offset} | Bloque con Content-Length y application/octet-stream | `{offset,ready}` con la siguiente posición en bytes. El último bloque valida el archivo mediante ffprobe |
| POST /api/video/{id}/analyse | `{}` | Inicia el borrador cuando todos los vídeos están listos |
| POST /api/video/{id}/model | `{wish}` | Pide un cambio de hasta 4000 caracteres al proveedor configurado. Envía el plan, las transcripciones y, si admite imágenes, la hoja de contactos JPEG |
| PATCH /api/video/{id} | Cambios parciales descritos abajo | Proyecto editado |
| POST /api/video/{id}/undo | `{}` | Recupera la última versión de plan y subtítulos |
| POST /api/video/{id}/preview | `{}` | Inicia MP4 de 360 × 640 |
| POST /api/video/{id}/render | `{}` | Inicia MP4 de 1080 × 1920 a 30 fps |
| POST /api/video/{id}/cancel | `{}` | Solicita cancelación del trabajo activo. Consultar el proyecto hasta que termine |
| GET /api/video/{id}/poster | — | JPEG del primer vídeo |
| GET /api/video/{id}/frames/{file}/{n} | — | JPEG de 240 px de ancho con el fotograma `n` (0 a 15) de los 16 repartidos a lo largo del original `file`. Se genera con ffmpeg la primera vez y se guarda en la carpeta privada del proyecto (`frame-{file}-{n}.jpg`, como mucho 16 por original); desaparece con el proyecto. 404 si el original o el número no existen o ffmpeg falla |
| POST /api/video/{id}/post | `{post_id}` | Vincula el proyecto a un post después de crearlo (`null` lo desvincula). Requiere Studio; el cliente del proyecto pasa a ser el del post. 400 si el post no existe o es de otro cliente |
| GET /api/video/{id}/preview | — | Vista previa video/mp4 |
| GET /api/video/{id}/final | — | Resultado video/mp4 |
| GET /api/video/{id}/download | — | Resultado como adjunto video.mp4 |
| POST /api/video/{id}/attach | `{}` | Copia el resultado en media_dir y devuelve el post actualizado. Requiere Studio configurado, post vinculado en idea o draft y directorios de exportación válidos. La exportación sigue requiriendo aprobación |

El campo `bytes` suma los tamaños de los archivos del proyecto, incluidas las subidas parciales. Tras completar una previa o un render se eliminan los MP4 generados sin referencia. Esta limpieza conserva los originales y las salidas vigentes.

El proyecto devuelve id, client_id, post_id, language, files, state, progress (0 a 1), error, plan y referencias opacas poster, preview y final (null hasta estar disponibles). Usar siempre las rutas GET de la tabla. Los medios admiten un rango de bytes, también abierto o sufijo, con 206 y Content-Range. Un rango imposible o múltiple da 416.

Cada archivo tiene `{id,size,audio,offset,ready}`. Enviar en serie hasta 8 MiB por bloque, desde cero. Tras una interrupción o 409, volver a consultar el proyecto y continuar desde offset si ready es falso. Se admiten hasta 20 archivos por proyecto. Añadir los vídeos antes del análisis. La música se puede añadir después. El servidor comprueba el espacio al registrar y al recibir bloques (507 si falta). Un archivo inválido devuelve 422 y vuelve a offset cero. Usar vídeo MOV/MP4 o Matroska/WebM y audio con pista reconocible, por ejemplo MP3, WAV, FLAC o M4A. El navegador nunca elige rutas.

El estado inicial es uploading. Las operaciones asíncronas devuelven el proyecto en analysing (análisis o modelo) o rendering (previa o final). Consultar GET hasta draft, done o failed. Solo se admite un trabajo a la vez. Un conflicto de estado, posición incorrecta o historial vacío devuelve 409. Se aplican los límites del modelo (429). Cada edición válida invalida las salidas anteriores. Los códigos de error estables son `cancelled`, `interrupted` tras reinicio, `analyse_failed`, `model_failed`, `preview_failed`, `render_failed`, `missing_ass`, `missing_zscale`, `missing_tonemap` e `invalid_plan_kept`. Este último indica que se conserva el plan anterior tras una respuesta inválida y un reintento si queda presupuesto.

Después del análisis, sources contiene metadatos por identificador de archivo y transcripts contiene listas de `[inicio,fin,texto]` en segundos del original. PATCH acepta cualquier subconjunto del ejemplo. clips sustituye la secuencia completa, music admite null y cues corrige índices desde cero. Los identificadores son cadenas. Se requiere entre 1 y 100 clips, mínimo 0,1 s por corte, focus entre 0 y 1, speed entre 0,5 y 2, volumen entre 0 y 1, título de hasta 90 caracteres y estilo white o yellow.

```json
{
  "clips": [{"file":"1","in":0.2,"out":2,"focus":[0.5,0.5],"speed":1}],
  "title":"En la playa",
  "subtitles":true,
  "style":"white",
  "cues":[{"file":"1","index":0,"text":"Buenos días"}],
  "music":{"file":"2","volume":0.2,"ducking":true}
}
```

### Instalación y diagnóstico

En la sección TOML `[video]` se pueden definir `max_bytes` (4294967296 por archivo por defecto), `font` (familia instalada) y `model` (ruta local del modelo de whisper.cpp). Sin modelo se omite la transcripción. La fuente automática usa Helvetica en macOS y fontconfig o Sans en otros sistemas. Ejecutar `homebird video capabilities --config config.toml` con el mismo entorno del servicio.

La [fórmula básica de Homebrew](https://formulae.brew.sh/formula/ffmpeg) puede carecer de libass y zimg. [ffmpeg-full](https://formulae.brew.sh/formula/ffmpeg-full) incluye ambas dependencias. Instalar con `brew install ffmpeg-full`, anteponer `$(brew --prefix ffmpeg-full)/bin` al PATH del servicio y reiniciarlo. Al arrancar se comprueban los filtros disponibles. Sin ass se intenta subtitles. Si faltan ambos, desactivar subtítulos y quitar el título. HDR necesita zscale y tonemap para convertir a SDR. Sin loudnorm la salida conserva la mezcla sin normalización de sonoridad.

<!-- M5: las pantallas estáticas (`src/homebird/web/`) se sirven desde la lista cerrada `FILES` de `channels/web.py`, con CSP estricta (`style-src 'self'`, sin `unsafe-inline`). -->
