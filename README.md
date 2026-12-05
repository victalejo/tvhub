# TV Hub

Smart TV casero para Raspberry Pi. La TV conectada por HDMI muestra una pantalla de
inicio con **YouTube** (interfaz de TV) y **Netflix**, y se controla desde el celular
con una app web: cruceta, trackpad, teclado y volumen.

## Cómo funciona

```
 iPhone (Safari / ícono en inicio)            Raspberry Pi
 ┌──────────────────────┐   WebSocket   ┌─────────────────────────────┐
 │ /remote              │ ────────────▶ │ tvhub (aiohttp, :8095)      │
 │ cruceta · trackpad   │               │  ├─ valida comandos         │
 │ teclado · volumen    │               │  ├─ CDP ─▶ Chromium --kiosk │──▶ TV (HDMI)
 └──────────────────────┘               │  └─ wpctl (volumen)         │
                                        └─────────────────────────────┘
```

- **Chromium propio** en modo kiosk, con su perfil y su puerto de depuración
  (`127.0.0.1:9333`). No toca el Chromium personal del usuario.
- **Teclas por CDP**: se mandan directo a la pestaña de la TV, sin depender del foco
  de ventanas.
- **YouTube** se abre en `youtube.com/tv` con un user-agent de televisor.
- **Netflix** usa navegación espacial: las flechas mueven un recuadro entre títulos
  y OK abre. En el reproductor las flechas vuelven a ser las nativas.
- **Netflix y Widevine**: el user-agent del Chromium de la TV es Linux aarch64. La Chromium de
  Raspberry Pi se presenta como ChromeOS, pero baja el Widevine de Linux; Netflix
  rechaza esa mezcla con el error E100.
- **Permisos y traducción** quedan bloqueados en el perfil de la TV, sin avisos.

## Enviar a la TV desde el celular

- **Desde el control**: pega un link en el campo «Pegar link…» y toca **▶ TV**.
- **Desde la hoja de compartir de iOS** (YouTube, Netflix, Safari…): crea un atajo en
  la app *Atajos* con estas acciones y activa *Mostrar en la hoja de compartir*
  (tipos: URLs y Texto):
  1. **Obtener contenido de URL** → `http://<ip-de-la-pi>:8095/api/cast?s=<sesión>`,
     método **POST**, cuerpo **JSON** con `url` = *Entrada del atajo*.
  2. (opcional) **Mostrar notificación** con el resultado.

  `<sesión>` es el valor de `?s=` que aparece en la dirección del control ya vinculado.
- Se aceptan enlaces de YouTube (`youtu.be`, `watch`, `shorts`, con lista), Netflix,
  HBO Max y Paramount+. YouTube se abre directo en el video dentro de la interfaz de TV;
  cualquier otro sitio se rechaza.
- Si YouTube muestra «¿Quién está viendo?», elige tu perfil con el control: el video
  arranca solo al elegirlo (YouTube recuerda el destino).

## Seguir viendo

El hub recuerda la última película o video de cada app (YouTube, Netflix, HBO Max,
Paramount+) cuando sales de ella, vuelves al inicio o envías otro link, y también la va
anotando cada 30 s por si la TV se apaga. En el inicio de la TV aparece un botón
**▶ Continuar** con lo último que viste, y en el control del celular, un botón por app.
Netflix y las demás retoman donde lo dejaste; YouTube abre el mismo video desde el inicio.

Se guarda en `~/.config/tvhub/recent.json` (solo tú lo lees) y no incluye portadas,
buscadores ni pantallas de inicio de sesión. Para borrar el historial, elimina ese archivo.

## Instalación (Raspberry Pi OS / Debian 13, escritorio labwc)

```bash
sudo apt install ./tvhub_0.3.0_all.deb
tvhub-setup            # como tu usuario, sin sudo; opcional: tvhub-setup HDMI-A-2
```

`tvhub-setup` crea la configuración, manda la ventana de la TV a la salida HDMI,
activa el servicio de usuario e imprime el **enlace de vinculación**. Ábrelo en el
celular (misma red o Tailscale) y usa *Compartir → Agregar a pantalla de inicio*.

El enlace contiene la llave guardada en `~/.config/tvhub/config.json`; no lo
compartas. Para invalidar los celulares vinculados, borra `token` de ese archivo
y reinicia: `systemctl --user restart tvhub`.

## Desarrollo

```bash
python3 -m pytest              # pruebas
ruff check tvhub tests         # lint
packaging/build-deb.sh         # construye dist/tvhub_<versión>_all.deb (requiere dpkg-deb)
```

Registros del servicio: `journalctl --user -u tvhub -f`.

## Seguridad

- `/tv` y `/api/launch` solo responden a la propia Pi y nunca a través de un proxy.
- El control exige la sesión derivada de la llave, por cookie o por `?s=`, y el
  WebSocket rechaza otros orígenes.
- `/api/cast` exige la sesión y rechaza otros orígenes; solo abre enlaces de las apps del catálogo.
- Todos los mensajes del celular se validan: teclas en lista blanca, desplazamientos
  acotados y texto limitado. La llave no se escribe en los registros.
