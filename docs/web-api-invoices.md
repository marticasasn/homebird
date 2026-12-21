# Borrador · No es una factura

Homebird organiza justificantes y prepara borradores. Las facturas se emiten en otro sistema. No hay numeración automática, envío al cliente ni presentación de impuestos.

Activa `studio` e `invoices` en `skills`. Para exportar, configura `skill_options.invoices.export_dir` con una ruta absoluta a un directorio privado, existente y de confianza. Mantén también la base SQLite y sus copias en almacenamiento privado.

Usa el prefijo `/api/invoices/` con una sesión válida y las cabeceras de [la API web](web-api.md). Muestra siempre `notice` junto a los resultados y conserva el aviso «Borrador · No es una factura» en formularios y errores. Trata los campos como texto plano, incluso si vienen del modelo. Los listados devuelven `items`. Las escrituras locales quedan auditadas. Envía solo los campos editables, sin metadatos de respuesta.

Los importes son céntimos de euro enteros no negativos. Los tipos son porcentajes enteros de 0 a 100 elegidos por quien usa Homebird. Las fechas siguen AAAA-MM-DD. Los ejemplos de tipos sirven para probar el cálculo.

## Gastos

- `POST extract` recibe `receipt` en base64 sin prefijo, JPEG o PNG de hasta 8 MiB. Solo esta operación comparte la foto con el proveedor configurado. Requiere compatibilidad con imágenes y consume presupuesto. Devuelve `proposal` con los campos reconocidos y `duplicates` con posibles coincidencias, o `error` si falla la extracción. No guarda el gasto. Muestra los datos, permite corregirlos y exige una acción explícita de confirmación antes de enviar el alta.
- `POST expenses` guarda el gasto introducido o confirmado por quien usa Homebird. Adjunta `receipt` de nuevo. Aquí también se admite PDF. Ejemplo de campos a completar con el justificante

```json
{"supplier":"Estudio","tax_id":"X","date":"2024-03-31","base":10005,"vat_rate":21,"vat":2101,"total":12106,"category":"Equipo","paid_with":"Tarjeta"}
```

- `GET expenses` lista los registros. `GET expenses/{id}` consulta uno y `PATCH expenses/{id}` modifica campos sueltos. Si se omite el archivo se conserva el anterior. El detalle y el guardado incluyen `duplicates` por proveedor, fecha y total. Se tolera un céntimo de diferencia tanto en la cuota como en la suma. El original se guarda en la base privada.
- `GET expenses/{id}/receipt` requiere sesión y descarga el original como adjunto JPEG, PNG o PDF. Devuelve 404 si falta.
- `DELETE expenses/{id}` elimina el gasto y su justificante de la base y devuelve `{ok:true}`. Las exportaciones anteriores se conservan.

### IVA desglosado y retenciones

La extracción de fotos y el registro admiten `taxes` en lugar de un tipo único y `withheld` opcional en céntimos, también con un solo tipo. Ejemplo de campos fiscales para un gasto con dos tipos

```json
{"taxes":[{"base":1000,"rate":10,"vat":100},{"base":2000,"rate":21,"vat":420}],"withheld":300,"total":3220}
```

Envía de 1 a 200 líneas. Se comprueba cada cuota y se suman las bases y cuotas en `base` y `vat`. Si envías estas sumas deben coincidir. Omite `vat_rate` cuando hay varios tipos. El total suma base e IVA y resta la retención, que no puede superar la base. Si envías `taxes` o `withheld`, se calcula el total cuando falta. En PATCH, `taxes` sustituye el desglose completo y `vat_rate` sin desglose vuelve al tipo único. Para quitar la retención envía cero.

## Ingresos y cobros

- `PATCH billing/{client_id}` crea o sustituye la ficha de un cliente de Studio con `name`, `tax_id` y `address`. `GET billing/{client_id}` la consulta.
- `POST income` crea un borrador con copia de la ficha. Cada línea indica su importe completo antes de impuestos. IVA e IRPF se redondean por separado sobre la suma de las líneas, medio céntimo hacia arriba. El total suma el IVA y resta la retención.

```json
{"client_id":1,"date":"2024-03-01","due":"2024-03-31","vat_rate":10,"irpf_rate":7,"lines":[{"description":"Sesión","amount":10005}]}
```

- Cada línea puede llevar además un `vat_rate` propio (0 a 100, entero); sin él usa el de la factura. `vat` suma las bases de cada tipo y redondea una vez por tipo; si ninguna lleva tipo propio el cálculo es el de siempre, de modo que los borradores guardados no cambian y no hace falta migración. El CSV del trimestre marca «mixto» en la columna de tipo cuando las líneas mezclan tipos. `lines[].vat_rate` se devuelve tal como se guardó.
- `GET income` y `GET income/{id}` consultan la lista y el detalle. `PATCH income/{id}` permite cambios parciales mientras sea borrador y refresca la ficha. Tras emitir fuera, envía solo `{"number":"EXT"}` con la referencia real. Desde entonces solo se permite corregir la referencia o marcar el cobro con `{"paid":true}` o deshacerlo con `false`.
- `DELETE income/{id}` elimina un borrador sin número y devuelve `{ok:true}`. Con número devuelve 409 incluso si ya se cobró.
- `GET income/{id}/print` sirve HTML imprimible. `GET unpaid` lista los emitidos pendientes por vencimiento con `days_late`. Los estados son `draft`, `issued_elsewhere`, `overdue` desde el día siguiente al vencimiento en la zona configurada y `paid`. `GET income/{id}/reminder` devuelve `text` para copiar si el cobro sigue pendiente.

## Resumen trimestral · No es una declaración fiscal

Envía `{"year":2024,"quarter":1}` con trimestre de 1 a 4.

- `POST quarter` devuelve `sales`, `costs` y `totals`. Usa la fecha del registro, incluye los ingresos emitidos fuera aunque sigan pendientes y excluye borradores sin número. `income` y `expenses` son bases. `vat_charged`, `vat_paid` y `withheld` suman IVA repercutido, soportado y retenciones de ingresos. Si hay gastos con retención, `expense_withheld` suma esas retenciones por separado.
- `POST export` propone crear una carpeta privada con `borrador.csv` (detalle en céntimos, UTF-8, separado por comas) y `justificantes/` con los originales sin modificar. Cada gasto ocupa una fila con el total neto y la retención en `IRPF_cent`. La columna `IVA_desglose` contiene la lista JSON si se facilitó. Con varios tipos se deja vacío `IVA_%`. Revisa el destino y aprueba mediante `POST /api/approvals/{id}/approve` con el campo `hash` recibido, o rechaza con `POST /api/approvals/{id}/reject`. Si cambian los registros incluidos o el destino, solicita otra exportación.
