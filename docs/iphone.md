# Usar Homebird en el iPhone

Necesitas el Mac encendido, despierto y con Homebird abierto. Si lo instalaste hace tiempo, actualízalo con el [instalador del Mac](mac.md). Conserva los datos.

## Primera conexión

1. Instala [Tailscale](https://tailscale.com/download) en el Mac y el iPhone. Inicia sesión en la misma red privada en ambos y comprueba que aparecen conectados.
2. En Homebird del Mac, abre **Ajustes → iPhone**. Copia el comando que aparece ahí. Abre Terminal con Spotlight, pega el comando y pulsa Intro.
3. Si Terminal indica que hace falta reiniciar Homebird, copia la línea que empieza por `launchctl` y ejecútala en Terminal. También puedes guardar tu trabajo, cerrar la sesión de usuario del Mac y volver a entrar. Espera unos segundos y vuelve a abrir Homebird.
4. En Safari del iPhone, abre la dirección completa que empieza por `https://` y acaba en `.ts.net`. La encontrarás en Terminal y en Ajustes del Mac.
5. En **Ajustes → Añadir un aparato** del Mac, pide un código. Escríbelo en el iPhone. Solo sirve una vez y caduca a los diez minutos. Si pides otro, usa el último.
6. En Safari, toca **Compartir → Añadir a pantalla de inicio**. Si al abrir el icono te vuelve a pedir un código, genera otro en el Mac.

Para subir un vídeo desde Fotos, abre Vídeo y selecciona el original. Mantén Homebird en primer plano durante la subida. Admite MOV con HEVC y envía bloques de hasta 8 MiB. El límite predeterminado es de 4 GiB por archivo. Si se corta, vuelve al proyecto y selecciona el mismo original para continuar.

## Comprobar o desactivar

En Terminal del Mac, pega una de estas líneas. La primera comprueba la conexión y la segunda desactiva el acceso privado.

```sh
~/Library/Application\ Support/Homebird/app/bin/homebird phone status
~/Library/Application\ Support/Homebird/app/bin/homebird phone off
```

Si ya tienes el comando `homebird` instalado, puedes usar `homebird phone on`, `homebird phone status` y `homebird phone off`. Sigue el aviso de reinicio si aparece. Desactiva el acceso antes de cambiar el puerto, renombrar el Mac en Tailscale o desinstalar Homebird. Si pierdes el teléfono, revócalo también en Ajustes. Desactivar la conexión conserva los dispositivos vinculados.

## Si no conecta

- Abre Homebird en el Mac y confirma que ambos dispositivos siguen conectados a Tailscale. Si cambiaste algo, vuelve a abrir Ajustes.
- Si falta MagicDNS o HTTPS, pide al administrador de la red que active MagicDNS, los certificados HTTPS y [Tailscale Serve](https://tailscale.com/kb/1312/serve). Vuelve a ejecutar el comando de activación. Los certificados públicos pueden revelar el nombre DNS del Mac en registros de transparencia. Evita datos personales en ese nombre.
- Si Serve ya tiene otra configuración, Homebird se detiene para conservarla. Pide a quien la configuró que la revise. No restablezcas Serve si tienes otros servicios.
- Si la dirección abre una página de error, comprueba el aviso de reinicio y vuelve a copiar la dirección completa.

Homebird sigue escuchando solo en el propio Mac. Serve usa HTTPS en el puerto 443 dentro de la red privada. Los dispositivos autorizados por las reglas de Tailscale pueden llegar a la pantalla de vinculación. Para acceder a los datos necesitan además una sesión de Homebird. No compartas el código.
