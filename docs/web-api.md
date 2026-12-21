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
| GET /api/devices | — | Lista de `{id,name,expires}` del propietario |
| DELETE /api/devices/{id} | — | `{}` revoca el dispositivo |
| POST /api/chatgpt/login | `{}` | `{state:"login"}` inicia OAuth en el navegador del Mac. 403 desde HTTPS remoto, 409 si hay otra operación |
| GET /api/chatgpt/status | — | `{state,status}` con estado de operación (idle, login, logout, done, error) y descripción de sesión sin credenciales |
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
| GET /api/images/{nombre} | — | Bytes con tipo image/jpeg, image/png, image/webp o image/heic. Usa el nombre recibido en image |
| GET /api/tasks | — | Lista de tareas programadas con su configuración y estado |
| GET /api/approvals | — | Lista pendiente de `{id,skill,action,preview,payload_hash,expires_at}` |
| POST /api/approvals/{id}/approve | `{hash}` | `{ok,message}`. Usa los 12 primeros caracteres de payload_hash. Si el propietario, hash, vigencia o estado no coinciden, ok=false |
| POST /api/approvals/{id}/reject | `{}` | `{message}` indica rechazo o ausencia de propuesta propia pendiente |

El hilo 0, Homebird, conserva avisos y solicitudes. El contador de lectura se comparte entre dispositivos. El historial enviado al proveedor incluye los últimos `web.history_messages` mensajes de texto (20 por defecto, de 1 a 200, incluido el actual), el perfil personal y el perfil del cliente como datos separados de las instrucciones. Solo se adjunta la imagen actual, en base64 sin prefijo y hasta 8 MiB decodificados. HEIC y los modelos sin visión producen una explicación sin llamar al modelo.

El flujo `text/event-stream` emite start con `{}`, cero o más delta con `{text}` y done con `{}` o `{interrupted:true}`. Desconectarse permite terminar y guardar. Un fallo emite error con `{code,message}` en lugar de done. Los códigos de proveedor son login_needed (iniciar sesión), plan_limit (límite), plan_not_eligible (plan sin acceso), offline (conexión) y other (resto).

## Studio

Requiere la habilidad studio habilitada (404 si falta). Los cambios explícitos del propietario se auditan. Un cliente admite name (obligatorio al crear), handle, activity, tone, language, notes y listas de cadenas avoid, hashtags y examples. Una publicación requiere client_id y type (reel, photo, carousel o story) al crear. Admite idea, script, hook, caption, listas hashtags y media, y planned (fecha y hora local, con desfase si es ambigua, o null). Las lecturas incluyen id y, para publicaciones, status. Identificadores desconocidos en operaciones de datos, campos inválidos y transiciones prohibidas dan 400.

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
| GET /api/studio/posts/{id}/history | — | Lista cronológica de `{status,changed,reason}` |
| POST /api/studio/posts/{id}/status | `{status,reason?}` | Publicación actualizada. Avanza un paso en idea → draft → ready → client_ok → published. Volver de ready o client_ok a draft exige motivo de hasta 1000 caracteres. published queda cerrado |
| POST /api/studio/posts/{id}/export | `{}` | Propuesta `{id,hash,skill,action,preview,expires_at}`. Solo se copia al aprobar. 400 si faltan directorios válidos o la vista previa supera 3600 caracteres |
| POST /api/studio/model | `{task,client_id,text?}` | `{items:[...]}` con ideas (5), hooks (3), captions (3) o rewrite (1). Un reintento por JSON inválido. Sin guardado automático. HTTP 200 con `{error:codigo}` de proveedor o other si falla la validación final. 429 si se agota el presupuesto o límite diario |
