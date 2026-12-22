# MaxsFibra — app Android para ONUs Huawei, ZTE, FiberHome, V‑SOL y OptiTimes

App de Group S & M · Max's Solution E.I.R.L., con su logo y colores (mismo estilo que mi-router).

App para que el cliente, conectado al Wi‑Fi de su ONU y con el **usuario y la
contraseña de la etiqueta**, pueda:

| | Huawei | ZTE | FiberHome | V‑SOL / OptiTimes |
|---|:---:|:---:|:---:|:---:|
| Cambiar nombre de la red (SSID) | ✅ | ✅ | ⏳ pendiente | ⏳ pendiente |
| Cambiar clave Wi‑Fi | ✅ | ✅ | ⏳ pendiente | ✅ |
| Ver equipos conectados | ✅ | ✅ (Wi‑Fi) | ✅ | ✅ (Wi‑Fi, solo MAC) |
| Bloquear / desbloquear equipos | ✅ filtro MAC Wi‑Fi | ✅ control de acceso Wi‑Fi | ✅ filtro MAC (corta Internet) | ✅ control de acceso Wi‑Fi |

Misma arquitectura que `wifi-changer` (Kivy + Buildozer + GitHub Actions).


## Pantalla de inicio: tres apps en una

Al abrir MaxsFibra aparece la pantalla de inicio con dos opciones:

- **Mi Wi‑Fi**: lo de siempre (nombre y clave del Wi‑Fi de la ONU, equipos, bloqueo).
- **Mi cuenta**: el portal de clientes RedPanel (antes la app aparte «Red Panel Clientes»).
  En la pestaña Inicio, bajo el estado del servicio, una tarjeta grande muestra la deuda
  («Tu deuda pendiente S/ …» con *Cómo pagar*) o «No tienes deuda · Estás al día en tus pagos».
  Además:
  estado del servicio (ACTIVO / CORTADO), facturas pendientes con *Cómo pagar* y envío del
  comprobante por WhatsApp, recibos pagados (filtro por año, compartir) y consumo de los
  últimos 12 meses (gráfico y tabla). Ingreso con **DNI/RUC** y **celular registrado**;
  la sesión queda guardada en el celular.

**Ingreso obligatorio.** Al abrir la app sin sesión, la primera pantalla pide **DNI y
celular** (bienvenida de MaxsFibra); hasta ingresar no se puede usar Mi Wi‑Fi ni Mi cuenta,
y el botón atrás cierra la app. Así el celular queda vinculado al cliente de RedPanel. La
sesión se guarda y **no hay botón para cerrarla**: se ingresa una sola vez (solo se vuelve a
pedir si el servidor da la sesión por vencida). Los técnicos entran con
**«Soy técnico»** (la misma clave de desbloqueo de siempre).

**Servicio cortado ⇒ «Mi Wi‑Fi» deshabilitado.** Si RedPanel informa el servicio como
cortado (suspendido), la opción *Mi Wi‑Fi* aparece en gris («bloqueado») y al tocarla explica
que debe pagar, con *Ver mi deuda*. El último estado se guarda en el celular (un cliente
cortado suele no tener internet), no se borra al cerrar sesión y se actualiza al abrir la app
o el portal; al pagar y quedar activo se habilita sola. El modo técnico no se bloquea.
Como el ingreso es obligatorio (abajo), aplica a todos los clientes.

El portal usa la API de RedPanel por **HTTPS**: `https://redmax.maxsolution.pe/api/v1`.
Formato actual (revisado contra el servidor en dic. 2026):

| Ruta | Respuesta |
|---|---|
| `POST /auth/login` `{usuario, clave}` | `{token, cliente}` · 401 «DNI o celular incorrectos» |
| `GET /cliente` | `{cliente: {codigo, nombre, estado, deuda, dia_pago, fecha_corte, motivo_corte, meses_pendientes[], plan{nombre, bajada, subida, precio}, ultimo_mensaje, …}}` |
| `GET /recibos` | `{recibos: [{numero, periodo "AAAA-MM", estado "pagado"/…, fecha_emision, vence, fecha_corte, fecha_pago, monto, pagado, saldo_pendiente, metodo_pago, …}]}` |
| `GET /consumo?meses=12` | `{meses: [{mes, bajada_bytes, subida_bytes}]}` |

**No usar `/facturas/pendientes`:** es la ruta antigua y no reconoce la sesión nueva (responde
«Su sesión expiró»). Los pendientes salen de los recibos no pagados y de `meses_pendientes`;
la deuda total es `cliente.deuda`. La app también entiende el formato antiguo.
Código: `onuchanger/portal.py` (API y normalización) y `portal_ui.py` (pantallas).

## Cable Maxs (TV en vivo)

Tercera opción del inicio. Es la app Cable Maxs (v1.5.0) integrada: la página `android/cablemaxs/index.html`
(con `hls.min.js` y `mpegts.js`) viaja como asset de Android (`file:///android_asset/cablemaxs/`) y se abre en un WebView nativo
(`java/com/onuchanger/tv/TvPanel.java`) encima de la app, igual que en la app original:
video a pantalla completa, pantalla siempre encendida, gira con el sensor, teclas del control
(menú/guía/adelantar = lista de canales, canal +/- = página, sin pausa). El botón atrás cierra
primero lo que esté abierto en la página y luego vuelve al inicio de MaxsFibra. Como los canales
llegan por `http://`, el manifiesto permite tráfico sin cifrar (`android/extra_manifest_application_arguments.xml`).
Entra solo con el usuario y la contraseña predeterminados (`cablemax`), sin que el cliente escriba nada.
Si el servicio está cortado (RedPanel), Cable Maxs se bloquea igual que «Mi Wi‑Fi» y, si estaba abierto, se cierra.
La llave de firma propia de Cable Maxs no se usa ni se sube al repo: todo se firma con la llave de MaxsFibra.

## Compilar el APK (sin SDK en tu PC)

1. Crea un repositorio en GitHub y sube **el contenido** de esta carpeta (incluida
   la carpeta oculta `.github`).
2. Pestaña **Actions** → *Compilar APK* arranca solo con cada push (o *Run workflow*).
   Primero corren las pruebas; la primera compilación tarda ~30–40 min, luego usa caché.
3. Descarga el artefacto **onu-fibra-apk** (zip con el .apk) e instálalo en el
   teléfono (activa "Instalar apps de origen desconocido").

En Linux/WSL: `pip install buildozer cython==0.29.34` y `buildozer android debug`.

## Versiones y firma (actualizar sin desinstalar)

- Cada compilación lleva versión **0.3.N** (N = número de compilación de GitHub) y un
  `versionCode` siempre creciente. Se ve en la app (bajo el logo y al pie) y en el
  archivo: artefacto **MaxsFibra-v0.3.N** → `MaxsFibra-v0.3.N.apk`.
- Todas se firman con la **misma llave**, guardada como secretos del repositorio
  `MAXSONU_KEYSTORE_B64` (la llave) y `MAXSONU_KEYSTORE_PASS` (su contraseña); nada de eso está en el código. Así cada APK nuevo se instala encima
  del anterior. Si el secreto falta, la compilación se detiene en vez de firmar con otra llave.
- Guarda una copia de `maxsonu.keystore` fuera de GitHub: sin ella, una futura app
  tendría que desinstalarse para instalar. Huella SHA‑256:
  `ED:80:9C:21:D6:61:36:2B:73:C2:CF:84:32:AB:EB:1B:93:33:E7:37:58:51:D2:6B:DA:C7:43:B3:F1:78:90:A0`

## Uso en el teléfono

1. Conéctate al Wi‑Fi de la ONU y abre la app: la IP se rellena sola.
   Tras la primera conexión correcta, la app **guarda** IP, marca, usuario y contraseña
   (almacenamiento privado de la app; se borra al desinstalar) y los rellena sola.
   *Olvidar usuario y contraseña guardados* los borra.
   Al conectar, la tarjeta 1 se oculta; *Cerrar sesión* vuelve a mostrarla.
2. Escribe usuario y contraseña de la etiqueta (si dejas el usuario vacío se usa
   el típico de la marca: Huawei `Epuser`, ZTE `user`, FiberHome `user`). **Conectar**.
3. **Wi‑Fi**: solo aparecen las redes **encendidas**, cada una con su nombre y sus casilleros
   de clave. Edita el nombre y/o escribe la clave nueva de la red que quieras → *Guardar*.
   **El celular se reconecta solo** con el nombre y la clave nuevos:
   - Android 11 o superior: aparece el aviso del sistema «¿Guardar red?» → *Guardar*.
   - Android 10: la primera vez, una notificación pide *Permitir* redes sugeridas.
   - Android 9 o menos: se conecta directamente.
   Si solo cambias el nombre, la app usa la clave actual que lee de la ONU.
4. **Equipos**: con la sesión iniciada, el botón **Bloquear equipos en la red** (junto a
   *Cerrar sesión*) abre una pantalla aparte con **Regresar** y **Cerrar sesión**; cada equipo muestra por qué red está conectado (**2.4 GHz**, **5 GHz** o cable).
   *Bloquear* / *Desbloquear*. El celular donde está la app aparece
   como **Este celular** y **no se puede bloquear** (la app y el servicio lo rechazan).

## ZTE con panel antiguo (F670L/F680/F660/F609 con firmware viejo)

Se reconoce por la página de inicio con `Frm_Logintoken` (encabezado verde «Please login
to continue…»). Driver: `onuchanger/drivers/zte_legacy.py`. Al elegir «ZTE», la app usa
este driver automáticamente si la ONU tiene el panel antiguo.

- Inicio de sesión: un solo intento por vez (la ONU se bloquea tras 3 fallos), con el
  cifrado que indique la página (SHA‑256 o MD5 con `UserRandomNum`, o sin cifrar).
  Esta ONU acepta **una sola sesión**: si el panel está abierto en el navegador, ciérralo.
- Wi‑Fi: lee `net_wlanm_essid1_t.gch` / `net_wlanm_secrity1_t.gch`; para cambiar reenvía
  el formulario de la página (`IF_ACTION=apply`, `_InstID`, `_SESSION_TOKEN`) y confirma
  leyendo otra vez.
- Código de verificación (`Validatecode`, en algunos ZTE de ISP): la app muestra la imagen
  igual que en V‑SOL y mantiene la sesión abierta.
- Equipos: solo para ver (`status_lan_info_t.gch`); bloquear aún no está disponible.
- **Probado solo con una ONU simulada**: falta confirmarlo con una F670L real.

## Diagnóstico de ONUs no reconocidas

Si *Conectar* falla, la ventana de error ofrece **Compartir diagnóstico**: la app guarda la
página de inicio de sesión de la ONU y las líneas relevantes de su JavaScript (cifrado de la
contraseña, tokens, código de verificación) y abre «Compartir» de Android (WhatsApp, correo).
No incluye la contraseña ni intenta iniciar sesión. Código: `onuchanger/diagnose.py`.

Pendiente con diagnóstico: OptiTimes **ZX8414DW** (interfaz azul Realtek, firmware V2.0,
LATIN_AMERICA_CONFIG).

## Realtek con firmware nuevo (V4.0.0, «XPON ONU» azul)

Revisado en una ONU real (firmware V4.0.0‑240520):

- Login `formLogin` con `username`/`password` (sin cifrar), `challenge` vacío y
  **`postSecurityFlag`**: suma de 16 bits de `postTableEncrypt()` (common.js) sobre
  «campo=valor&…» en orden, incluido el botón pulsado (`save=Login`). La ONU la recalcula
  sobre lo que recibe; se envía con la misma codificación que el navegador. Réplica:
  `post_security_flag()` en `realtek.py` (verificada contra la función de la ONU).
- La clave actual en `_wpaPSK[]` viene en **base64** (la página hace `decode64`): la app la
  decodifica para mostrarla y comparar.
- Clave Wi‑Fi (`formWlEncrypt`): va en base64 en `encodepskValue` (sin `pskValue`) más
  `save=Apply Changes` y `postSecurityFlag`.
- Todas las peticiones (también *Logout* y bloqueo) llevan `postSecurityFlag`.
- **Nombre de la red** (`wlbasic.asp` → `formWlanSetup`, red principal de cada banda): la
  página fija banda/ancho/canal/potencia por JavaScript al cargar
  (`document.wlanSetup.X.value = N`, `defaultChan`); la app los lee igual, calcula
  `basicrates`/`operrates`/`Band2G5GSupport` como `saveChanges()` y confirma releyendo.
  Las redes extra (Multiple AP) siguen solo con cambio de clave.

## V‑SOL / OptiTimes con código de verificación

Algunas ONUs Realtek (V‑SOL, OptiTimes) piden un **código de verificación** al iniciar sesión:

- Si el código viene escrito en la página (campo oculto `check_code`), la app lo completa sola.
- Si es una **imagen**, la app la muestra en la ventana *Código de verificación* con un
  casillero, **Ingresar**, **Otro código** y **Cancelar**. Si el código es incorrecto, muestra
  uno nuevo.
- Si la ONU no pide código, no se muestra nada.

Con código, la sesión con la ONU se mantiene abierta entre acciones (cambiar Wi‑Fi, bloquear,
actualizar lista) para no pedirlo cada vez; si vence, se vuelve a pedir. *Cerrar sesión* la
cierra. Detección: `find_captcha_image()` en `onuchanger/drivers/realtek.py`.

## Actualizaciones desde el panel (APP Max Fibra)

Las versiones nuevas se publican en el panel **Red Maxs Solution → APP Max Fibra**
(`https://redmax.maxsolution.pe/app-fibra`):

1. Descarga el APK de GitHub Actions (artefacto `MaxsFibra-v0.3.N`).
2. En *APP Max Fibra* → *Subir una versión*: número de versión **igual al del APK**
   (ej. `0.3.15`), el archivo `.apk`, qué cambió (opcional) y, si hace falta, marca
   *Actualización obligatoria* → **Subir versión**.

Al abrirse, la app consulta `GET /api/v1/app-fibra/version` (público). Si la versión
publicada es mayor que la instalada, muestra **Nueva versión X disponible** con
**Actualizar**; si es obligatoria, una ventana que no deja usar la app hasta actualizar.
*Actualizar* descarga `/api/v1/app-fibra/descargar` desde la propia app (con porcentaje;
si la conexión se corta, reanuda donde quedó) y comprueba el tamaño y el SHA‑256 que
informa el panel. Luego instala con el instalador de Android (PackageInstaller): aparece la
ventana «¿Actualizar esta app?». La primera vez Android pide permitir *Instalar apps
desconocidas* para MaxsFibra. Si algo falla, la app ofrece **Descargar con el navegador**.
Como todas las versiones usan la misma llave, se instala encima.
Si la huella SHA‑256 que publica el panel es igual a la del APK instalado, la app sabe que
ya está al día aunque el número de versión del panel esté mal escrito; además «3.34» se
entiende como «0.3.34». Código: `onuchanger/update.py`.

## Verificación del proveedor (igual que mi-router)

Al pulsar **Conectar**, la app hace ping a **10.99.0.1** (equipo de la Red
MaxSolution). Si no responde, no entra a la ONU y muestra *Sin conexión con el
proveedor* con los teléfonos 996 770 477 · 982 877 033, un botón de **WhatsApp**
para cada uno y el aviso de que solo es para clientes. Si el teléfono no permite
ping, se usa una prueba TCP como alternativa (`onuchanger/isp.py`, copiado de
mi-router).

**Modo técnico:** el botón *Desbloquear* pide la misma contraseña de técnico que
mi-router (en el código solo está su hash) y deja la app sin verificación en ese
celular; para salir, toca *Modo técnico activo* y elige **Salir del modo técnico**.
Ante cualquier otro error, el aviso ofrece **Abrir panel de la ONU** en el navegador.

**Salir de la aplicación** está en la pantalla inicial. Con la sesión iniciada, el
botón **Cerrar sesión** vuelve a la pantalla inicial (los datos guardados se conservan).

**Contraseña incorrecta:** si la ONU rechaza el usuario o la contraseña, la app muestra la
ventana *Contraseña incorrecta* (error `WrongPassword` en los drivers).

**Mostrar contraseña actual:** botón en la tarjeta del Wi‑Fi que muestra la contraseña actual
de cada red (si la ONU la informa).

**Wi‑Fi:** cada red (2.4 GHz y 5 GHz) tiene el título *Nombre de la red* con su casillero y,
debajo, *Contraseña de la red* con sus dos casilleros;
la red con la clave vacía conserva la suya. La app no tiene opción para apagar redes.

## Seguridad: qué hace y qué no

- Solo usa la interfaz web local de la ONU con las credenciales del cliente.
  No usa cuentas de superadministrador ni vulnerabilidades.
- Cada cambio relee la configuración y confirma que se aplicó; si no, avisa.
- Si el filtro de la ONU está en **lista blanca**, la app **no toca nada**: añadir
  un equipo ahí lo permitiría en vez de bloquearlo.
- Bloquear en Huawei y ZTE añade una regla en cada red encendida (2.4 y 5 GHz),
  para que el equipo no salte de banda.
- Intentos fallidos: Huawei bloquea ~1 min tras 3 intentos; FiberHome igual. La
  app muestra el mensaje y no reintenta sola.

## Estructura

| Archivo | Rol |
|---|---|
| `onuchanger/base.py` | `OnuDriver` (interfaz), modelos, validaciones, lector de constructores JS |
| `onuchanger/detect.py` | gateway (Android/PC) + detección de marca sin credenciales |
| `onuchanger/drivers/huawei.py` | Huawei: `login.cgi`, `WlanBasic.asp`, `set.cgi`, filtro MAC Wi‑Fi |
| `onuchanger/drivers/zte.py` | ZTE "ThinkLua": `menuView/menuData`, firma `Check` RSA, clave AES, ACL Wi‑Fi |
| `onuchanger/drivers/fiberhome.py` | FiberHome: `/cgi-bin/ajax`, `loginpd` AES, filtro MAC IPv4 |
| `onuchanger/drivers/realtek.py` | V‑SOL / OptiTimes (Realtek "boa"): `formLogin`, `formWlEncrypt`, `formWlAc` |
| `onuchanger/service.py` | operaciones de la interfaz (sin Kivy, testeable) |
| `onuchanger/cli.py` | línea de comandos para probar con equipos reales |
| `main.py` | interfaz Android (Kivy) |
| `tests/` | ONUs simuladas (servidores HTTP reales) + pruebas |

## Probar con una ONU real desde el PC

```bash
pip install -r requirements.txt
python -m onuchanger listar                               # autodetecta IP y marca
python -m onuchanger --marca zte --usuario user wifi --red 1 --nombre "MiRed" --clave
python -m onuchanger bloquear AA:BB:CC:DD:EE:FF
python -m onuchanger desbloquear AA:BB:CC:DD:EE:FF
python -m pytest -q                                       # pruebas con ONUs simuladas
```

**Antes de repartir la app, prueba cada modelo real** (al menos uno por marca y
firmware que tengas en la red): `listar`, cambiar el nombre de una red de prueba
y bloquear/desbloquear un equipo propio.

## Cobertura y límites conocidos

**Huawei.** EchoLife/OptiXstar con `/asp/GetRandCount.asp` (HG8145V5, EG8145V5,
HG8145X6, HG8546M, HG8245H…). Lee `WlanBasic.asp` (rama `amp`) y, si no existe,
`wlanbasic.asp` (rama `bbsp`). Algunos firmwares de operador ocultan el menú
Wi‑Fi a la cuenta de usuario; ahí la app lo indica. Si una red Huawei está
**abierta** (sin seguridad), poner clave desde la app no activa WPA2: hay que
hacerlo una vez en el panel web. ZTE sí la pasa a WPA2 automáticamente.

**ZTE.** Firmwares con `/?_type=loginData` (F670L, F680, F6600P, F6201B,
F660 v6+…). Los paneles antiguos (`getpage.gch`) no están soportados aún.

**V‑SOL / OptiTimes (Realtek "boa").** Un solo driver para las ONUs con SoC
Realtek (RTL9601D/9602C/9607C) y panel `/boaform/admin/…`, que es lo que usan
V‑SOL y OptiTimes. Como cada fabricante personaliza el HTML, el driver lee el
formulario real del equipo (login con `username`/`psd` o `username1`/`psd1`,
`csrftoken`, código de verificación) y lo reenvía cambiando solo lo necesario.
La banda (2.4/5 GHz) se lee del propio equipo. Al cambiar la clave reenvía el
tipo de seguridad, cifrados y PMF actuales (de `_encrypt[k]`, `_wpa2uCipher[k]`…)
y comprueba después que la clave quedó guardada. Una red abierta pasa a WPA2‑AES.
- **Nombre de la red pendiente:** el formulario `formWlanSetup` lleva banda,
  canal, WMM, SSID oculto, etc. que arma el JavaScript de la página; reenviarlo
  mal cambiaría la radio del cliente. Para activarlo hace falta una captura (abajo).
- La lista de equipos de esta página solo trae la MAC (sin nombre ni IP).
- Hecho a partir del SDK Realtek de ONTs y del webroot de un firmware RTL9607C de
  producción; **no probado aún en una V‑SOL ni una OptiTimes reales.**

**Capturas que faltan** (mismo procedimiento para FiberHome y V‑SOL/OptiTimes):

**FiberHome — Wi‑Fi pendiente.** El login, la lista de equipos y el filtro MAC
están documentados públicamente; los métodos `ajaxmethod` de la página Wi‑Fi
no. Para no enviar peticiones adivinadas a equipos de clientes, esa función está
desactivada. Para activarla hace falta **una captura de un equipo real**:

1. En un PC conectado a una FiberHome, entra a `http://192.168.1.1`, inicia sesión.
2. F12 → pestaña **Red** (Network) → marca *Conservar registro*.
3. Ve a la página Wi‑Fi, cambia el nombre de la red a uno de prueba y guarda.
4. Clic derecho en la lista → **Guardar todo como HAR** (o copia la petición
   `POST /cgi-bin/ajax` del guardado y la `GET` que carga la página).
5. Cambia la clave Wi‑Fi del HAR por una falsa antes de compartirlo.

Con eso se completa `drivers/fiberhome.py` (`get_wifi_networks` / `set_wifi`).
Para V‑SOL / OptiTimes: lo mismo, pero en **Wireless → Basic Settings**
(`wlbasic.asp`): cambia el nombre de la red y pulsa *Apply Changes*. Así se
completa el cambio de nombre en `drivers/realtek.py`.

## Fuentes del protocolo

Flujos tomados de proyectos abiertos que los verificaron en equipos reales:
onlypfachi/hg-router-script y MichaelCommitsAt3AM/home_wifi_manager (Huawei:
login, equipos, filtro MAC), tariqahmed78/newage2 y TheIcelandicguy/huawei_ont
(Huawei Wi‑Fi), zxlawdx/acess_manager y juacas/zte_tracker (ZTE login, SSID,
cifrado), Cheikh-Nakamoto/Kergui-Fibre-Manager (ZTE ACL Wi‑Fi),
mcbyte-it/fiberhome_exporter y julesssssssswrld/PLDC (FiberHome),
cubieb/2PORTONT (SDK Realtek de ONTs: `fmwlan.c`, páginas `wl*.asp`),
bhvym-sudo/sharp-wifi (webroot RTL9607C de producción) y nkitsaini/wifi_util
(login Realtek con código de verificación).
