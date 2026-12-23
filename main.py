"""MaxsFibra (Kivy): Wi‑Fi y equipos conectados de ONUs de fibra Huawei, ZTE, FiberHome, V‑SOL y OptiTimes."""
import json
import os
import socket
import threading
from urllib.parse import quote

from kivy.app import App
from kivy.logger import Logger
from kivy.utils import platform
from kivy.clock import Clock, mainthread
from kivy.uix.scrollview import ScrollView
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, ObjectProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager, SlideTransition
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.graphics import Color, Rectangle

from onuchanger.android_wifi import on_android, save_and_connect
from onuchanger import diagnose
from onuchanger.portal import Portal
import portal_ui
from onuchanger.update import AndroidInstaller, DownloadError, check_update, download_apk, installed_apk_sha256
from onuchanger.base import CaptchaRequired, OnuError, WrongPassword
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.image import Image as KivyImage
from onuchanger.version import VERSION
from onuchanger.isp import ISP_MESSAGE, ISP_PHONES, WHATSAPP_TEXT, check_unlock_password, isp_reachable
from onuchanger.service import (BRAND_KEYS, USER_HINTS, Connection, block, change_wifi_each, connect, disconnect,
                                list_devices,
                                suggest_host, unblock)

Window.softinput_mode = "below_target"  # el teclado no tapa el campo activo

# Paleta tomada del logo de Group S & M / Max's Solution (verdes), igual que mi-router
BG = (0.945, 0.969, 0.933, 1)       # verde muy claro de fondo
DARK = (0.106, 0.420, 0.208, 1)     # verde oscuro del logo
GREEN = (0.180, 0.620, 0.310, 1)    # verde principal
LIME = (0.553, 0.776, 0.247, 1)     # verde lima del logo
BLUE = GREEN                        # botones principales
RED = (0.839, 0.271, 0.271, 1)
GREY = (0.62, 0.67, 0.63, 1)
SOFT = (0.86, 0.93, 0.83, 1)
TEXT = (0.122, 0.176, 0.141, 1)
MUTED = (0.42, 0.48, 0.44, 1)

KV = """
#:import dp kivy.metrics.dp

#:set BG (0.945, 0.969, 0.933, 1)
#:set DARK (0.106, 0.420, 0.208, 1)
#:set GREEN (0.180, 0.620, 0.310, 1)
#:set LIME (0.553, 0.776, 0.247, 1)
#:set TEXT (0.122, 0.176, 0.141, 1)
#:set MUTED (0.42, 0.48, 0.44, 1)
#:set GRAY (0.70, 0.74, 0.71, 1)

<Popup>:
    background: ""
    background_color: 1, 1, 1, 1
    title_color: 0.106, 0.420, 0.208, 1
    title_size: "19sp"
    separator_color: 0.553, 0.776, 0.247, 1
    separator_height: dp(3)
    overlay_color: 0, 0.12, 0.05, 0.55

<Field@TextInput>:
    multiline: False
    write_tab: False
    size_hint_y: None
    height: dp(48)
    font_size: "16sp"
    padding: [dp(12), dp(13)]
    background_normal: ""
    background_active: ""
    background_disabled_normal: ""
    background_color: (0.93, 0.95, 0.92, 1) if self.disabled else (1, 1, 1, 1)
    foreground_color: TEXT
    disabled_foreground_color: MUTED
    hint_text_color: MUTED
    cursor_color: GREEN
    canvas.after:
        Color:
            rgba: GREEN if self.focus else (0.80, 0.88, 0.78, 1)
        Line:
            width: dp(1.4) if self.focus else dp(1)
            rounded_rectangle: (self.x, self.y, self.width, self.height, dp(12))

<Section@Label>:
    size_hint_y: None
    height: dp(30)
    text_size: self.width, None
    halign: "left"
    bold: True
    font_size: "17sp"
    color: DARK

<Hint@Label>:
    size_hint_y: None
    height: self.texture_size[1] + dp(4)
    text_size: self.width, None
    halign: "left"
    font_size: "13sp"
    color: MUTED

<RoundButton>:
    background_normal: ""
    background_down: ""
    background_disabled_normal: ""
    background_color: 0, 0, 0, 0
    color: 1, 1, 1, 1
    bold: True
    canvas.before:
        Color:
            rgba: GRAY if self.disabled else ((self.bg[0] * 0.85, self.bg[1] * 0.85, self.bg[2] * 0.85, 1) if self.state == "down" else self.bg)
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.radius]

<BigButton@RoundButton>:
    size_hint_y: None
    height: dp(50)
    font_size: "17sp"

<SoftButton@RoundButton>:
    bg: 0.86, 0.93, 0.83, 1
    color: DARK
    size_hint_y: None
    height: dp(46)
    font_size: "15sp"

<LinkButton@Button>:
    size_hint_y: None
    height: dp(30)
    font_size: "14sp"
    background_normal: ""
    background_down: ""
    background_color: 0, 0, 0, 0
    color: DARK

<Card>:
    orientation: "vertical"
    size_hint_y: None
    height: self.minimum_height
    padding: dp(16), dp(14)
    spacing: dp(10)
    canvas.before:
        Color:
            rgba: 0, 0.25, 0.1, 0.06
        RoundedRectangle:
            pos: self.x, self.y - dp(2)
            size: self.size
            radius: [dp(18)]
        Color:
            rgba: 1, 1, 1, 1
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(18)]

<Spinner>:
    background_normal: ""
    background_down: ""
    background_color: 0.86, 0.93, 0.83, 1
    color: 0.106, 0.420, 0.208, 1
    bold: True

<SpinnerOption>:
    background_normal: ""
    background_color: 1, 1, 1, 1
    color: 0.122, 0.176, 0.141, 1
    height: dp(46)

<HomeOption@RoundButton>:
    size_hint_y: None
    height: dp(118)
    halign: "center"
    valign: "middle"
    text_size: self.width - dp(24), None
    markup: True
    font_size: "15sp"
    radius: dp(20)

<Home>:
    canvas.before:
        Color:
            rgba: BG
        Rectangle:
            pos: self.pos
            size: self.size
    ScrollView:
        do_scroll_x: False
        BoxLayout:
            orientation: "vertical"
            padding: dp(16), dp(18), dp(16), dp(24)
            spacing: dp(14)
            size_hint_y: None
            height: self.minimum_height
            Card:
                padding: dp(12), dp(12), dp(12), dp(14)
                spacing: dp(2)
                Image:
                    source: app.directory + "/logo.png"
                    size_hint_y: None
                    height: dp(130)
                    fit_mode: "contain"
                Label:
                    text: "MaxsFibra"
                    font_size: "26sp"
                    bold: True
                    color: DARK
                    size_hint_y: None
                    height: dp(36)
                Label:
                    text: "Versión " + app.version_text
                    color: GREEN
                    bold: True
                    font_size: "13sp"
                    size_hint_y: None
                    height: dp(18)
            # aviso de actualización (lo consulta la parte del Wi‑Fi al abrir la app)
            Card:
                opacity: 1 if (app.onu and app.onu.update_version) else 0
                disabled: not (app.onu and app.onu.update_version)
                height: self.minimum_height if (app.onu and app.onu.update_version) else 0
                padding: (dp(16), dp(12)) if (app.onu and app.onu.update_version) else (0, 0)
                Label:
                    text: "Nueva versión " + (app.onu.update_version if app.onu else "") + " disponible"
                    color: DARK
                    bold: True
                    font_size: "16sp"
                    text_size: self.width, None
                    halign: "center"
                    size_hint_y: None
                    height: self.texture_size[1] + dp(4)
                BigButton:
                    text: (app.onu.update_status if app.onu else "") or "Actualizar"
                    disabled: app.onu.updating if app.onu else True
                    on_release: app.onu.do_update()
            Label:
                text: "¿Qué quieres hacer?"
                color: TEXT
                bold: True
                font_size: "18sp"
                size_hint_y: None
                height: dp(30)
            HomeOption:
                text: ("[size=20sp][b]Mi Wi‑Fi (bloqueado)[/b][/size]\\nTu servicio está cortado. Paga tu deuda para volver a cambiar tu Wi‑Fi" if app.wifi_blocked else "[size=20sp][b]Mi Wi‑Fi[/b][/size]\\nCambia el nombre y la contraseña de tu Wi‑Fi, mira y bloquea los equipos conectados")
                bg: (0.62, 0.66, 0.63, 1) if app.wifi_blocked else (0.180, 0.620, 0.310, 1)
                on_release: app.open_onu()
            HomeOption:
                text: "[size=20sp][b]Mi cuenta[/b][/size]\\nEstado del servicio, deudas, recibos pagados y consumo de internet"
                bg: 0.106, 0.420, 0.208, 1
                on_release: app.open_portal()
            HomeOption:
                text: ("[size=20sp][b]Cable Maxs (bloqueado)[/b][/size]\\nTu servicio está cortado. Paga tu deuda para volver a ver tus canales" if app.wifi_blocked else "[size=20sp][b]Cable Maxs[/b][/size]\\nTV en vivo: mira tus canales de cable en el celular o en el televisor")
                bg: (0.62, 0.66, 0.63, 1) if app.wifi_blocked else (0.098, 0.329, 0.627, 1)
                on_release: app.open_tv()
            SoftButton:
                text: "Salir de la aplicación"
                on_release: app.stop()
            Label:
                text: "Group S & M · Max's Solution E.I.R.L."
                color: MUTED
                font_size: "12sp"
                size_hint_y: None
                height: dp(24)

<Root>:
    canvas.before:
        Color:
            rgba: BG
        Rectangle:
            pos: self.pos
            size: self.size
    ScrollView:
        do_scroll_x: False
        BoxLayout:
            orientation: "vertical"
            padding: dp(14), dp(14), dp(14), dp(24)
            spacing: dp(12)
            size_hint_y: None
            height: self.minimum_height

            SoftButton:
                text: "Volver al inicio"
                height: dp(42)
                font_size: "14sp"
                on_release: app.go_home()

            # ---------- encabezado con el logo ----------
            Card:
                padding: dp(12), dp(10), dp(12), dp(12)
                spacing: dp(2)
                Image:
                    source: app.directory + "/logo.png"
                    size_hint_y: None
                    height: dp(120) if not root.connected else dp(72)
                    fit_mode: "contain"
                Label:
                    text: "MaxsFibra"
                    font_size: "24sp"
                    bold: True
                    color: DARK
                    size_hint_y: None
                    height: dp(34)
                Label:
                    text: "Versión " + app.version_text
                    color: GREEN
                    bold: True
                    font_size: "13sp"
                    size_hint_y: None
                    height: dp(18)
                Label:
                    text: "Huawei · ZTE · FiberHome · V‑SOL · OptiTimes"
                    color: MUTED
                    font_size: "13sp"
                    size_hint_y: None
                    height: dp(20)
                Widget:
                    size_hint_y: None
                    height: dp(4)
                    canvas:
                        Color:
                            rgba: LIME
                        RoundedRectangle:
                            pos: self.center_x - dp(40), self.y
                            size: dp(80), dp(4)
                            radius: [dp(2)]

            # ---------- actualización disponible (panel «APP Max Fibra») ----------
            Card:
                opacity: 1 if root.update_version else 0
                disabled: not root.update_version
                height: self.minimum_height if root.update_version else 0
                padding: (dp(16), dp(12)) if root.update_version else (0, 0)
                Label:
                    text: "Nueva versión " + root.update_version + " disponible"
                    color: DARK
                    bold: True
                    font_size: "16sp"
                    text_size: self.width, None
                    halign: "center"
                    size_hint_y: None
                    height: self.texture_size[1] + dp(4)
                Hint:
                    text: root.update_notes
                    halign: "center"
                    height: (self.texture_size[1] + dp(4)) if root.update_notes else 0
                BigButton:
                    text: root.update_status or "Actualizar"
                    disabled: root.updating
                    on_release: root.do_update()

            # ---------- pantalla de equipos (se abre con "Bloquear equipos en la red") ----------
            Card:
                id: devcard
                opacity: 1 if (root.connected and root.devices_open) else 0
                disabled: not (root.connected and root.devices_open)
                height: self.minimum_height if (root.connected and root.devices_open) else 0
                padding: (dp(16), dp(14)) if (root.connected and root.devices_open) else (0, 0)
                BoxLayout:
                    size_hint_y: None
                    height: dp(48)
                    spacing: dp(10)
                    SoftButton:
                        text: "Regresar"
                        height: dp(48)
                        font_size: "15sp"
                        on_release: root.close_devices()
                    SoftButton:
                        text: "Cerrar sesión"
                        height: dp(48)
                        font_size: "15sp"
                        on_release: root.logout()
                Section:
                    text: "Bloquear equipos en la red" if root.can_block else "Ver equipos en la red"
                Label:
                    text: root.session_text
                    color: MUTED
                    font_size: "13sp"
                    text_size: self.width, None
                    size_hint_y: None
                    height: self.texture_size[1] + dp(2)
                Hint:
                    text: root.devices_note or "Toca Bloquear para que un equipo deje de usar tu Wi‑Fi."
                BoxLayout:
                    id: devs
                    orientation: "vertical"
                    size_hint_y: None
                    height: self.minimum_height
                    spacing: dp(6)
                SoftButton:
                    text: "Actualizar lista"
                    disabled: root.busy or not root.devices_open
                    on_release: root.do_refresh()

            # ---------- sesión abierta (reemplaza a la tarjeta 1) ----------
            Card:
                opacity: 1 if root.main_view else 0
                disabled: not root.main_view
                height: self.minimum_height if root.main_view else 0
                padding: (dp(16), dp(12)) if root.main_view else (0, 0)
                Label:
                    text: root.session_text
                    color: DARK
                    bold: True
                    font_size: "15sp"
                    text_size: self.width, None
                    halign: "center"
                    size_hint_y: None
                    height: self.texture_size[1] + dp(4)
                BoxLayout:
                    size_hint_y: None
                    height: dp(54)
                    spacing: dp(10)
                    RoundButton:
                        text: "Bloquear equipos en la red" if root.can_block else "Ver equipos en la red"
                        bg: 0.839, 0.271, 0.271, 1
                        font_size: "14sp"
                        halign: "center"
                        text_size: self.width - dp(8), None
                        on_release: root.open_devices()
                    SoftButton:
                        text: "Cerrar sesión"
                        height: dp(54)
                        font_size: "14sp"
                        on_release: root.logout()

            # ---------- 1. acceso (se oculta una vez iniciada la sesión) ----------
            Card:
                opacity: 0 if root.connected else 1
                disabled: root.connected
                height: 0 if root.connected else self.minimum_height
                padding: (0, 0) if root.connected else (dp(16), dp(14))
                Section:
                    text: "1. Datos de la etiqueta de tu ONU"
                Field:
                    id: host
                    hint_text: "IP de la ONU (ej. 192.168.1.1)"
                    input_filter: lambda t, undo: t if t in "0123456789.:" else ""
                Spinner:
                    id: brand
                    text: "Detectar marca"
                    values: ["Detectar marca", "Huawei", "ZTE", "FiberHome", "V‑SOL", "OptiTimes"]
                    size_hint_y: None
                    height: dp(48)
                    on_text: root.on_brand(self.text)
                Field:
                    id: user
                    hint_text: "Usuario de la etiqueta (déjalo vacío si no sabes)"
                Field:
                    id: admin
                    password: True
                    hint_text: "Contraseña de la etiqueta"
                BigButton:
                    text: "Conectando…" if root.busy and not root.connected else "Conectar"
                    disabled: root.busy
                    on_release: root.do_connect()
                BoxLayout:
                    size_hint_y: None
                    height: dp(44)
                    spacing: dp(10)
                    SoftButton:
                        text: "Abrir panel de la ONU"
                        height: dp(44)
                        font_size: "14sp"
                        on_release: root.open_panel()
                    SoftButton:
                        text: "Modo técnico activo" if root.unlocked else "Desbloquear"
                        height: dp(44)
                        font_size: "14sp"
                        on_release: root.ask_unlock()
                SoftButton:
                    text: "Salir de la aplicación"
                    on_release: root.exit_app()
                LinkButton:
                    text: "Olvidar usuario y contraseña guardados" if root.has_saved else ""
                    height: dp(28) if root.has_saved else 0
                    disabled: not root.has_saved
                    color: MUTED
                    font_size: "13sp"
                    on_release: root.forget_login()

            # ---------- estado ----------
            Label:
                text: root.status
                color: root.status_color
                bold: True
                font_size: "14sp"
                text_size: self.width, None
                size_hint_y: None
                height: self.texture_size[1] + dp(6)
                halign: "center"

            # ---------- 2. Wi-Fi ----------
            Card:
                opacity: 1 if root.main_view else 0
                disabled: not root.main_view
                height: self.minimum_height if root.main_view else 0
                padding: (dp(16), dp(14)) if root.main_view else (0, 0)
                Section:
                    text: "2. Nombre y clave del Wi‑Fi"
                Hint:
                    text: root.wifi_note
                    height: (self.texture_size[1] + dp(4)) if root.wifi_note else 0
                SoftButton:
                    text: "Enviar diagnóstico de esta ONU"
                    height: dp(46) if root.wifi_diag else 0
                    opacity: 1 if root.wifi_diag else 0
                    disabled: not root.wifi_diag
                    on_release: root.share_diagnostic(root.wifi_note, extra=root.wifi_diag)
                SoftButton:
                    text: "Ocultar contraseña actual" if root.show_current else "Mostrar contraseña actual"
                    height: dp(46) if root.can_wifi else 0
                    opacity: 1 if root.can_wifi else 0
                    disabled: not root.can_wifi
                    on_release: root.show_current = not root.show_current
                BoxLayout:
                    id: nets
                    orientation: "vertical"
                    size_hint_y: None
                    height: self.minimum_height
                    spacing: dp(6)
                Hideable:
                    # Controles de Wi‑Fi: se pliegan por completo si la marca no lo permite.
                    orientation: "vertical"
                    spacing: dp(10)
                    size_hint_y: None
                    height: self.minimum_height if root.can_wifi else 0
                    opacity: 1 if root.can_wifi else 0
                    disabled: not root.can_wifi
                    BoxLayout:
                        size_hint_y: None
                        height: dp(36)
                        CheckBox:
                            size_hint_x: None
                            width: dp(40)
                            color: DARK
                            on_active: root.show_passwords(self.active)
                        Label:
                            text: "Mostrar contraseñas"
                            color: TEXT
                            text_size: self.size
                            valign: "middle"
                    Hint:
                        text: ("Deja la clave vacía para cambiar solo el nombre. " if root.can_rename else "Deja vacía la clave de la red que no quieras cambiar. ") + "Al guardar, el celular se reconecta solo con los datos nuevos; los demás equipos deben volver a entrar."
                    BigButton:
                        text: "Aplicando…" if root.busy else "Guardar cambios de Wi‑Fi"
                        disabled: root.busy or not root.can_wifi
                        on_release: root.do_change()

            Label:
                text: "Group S & M · Max's Solution E.I.R.L. · MaxsFibra v" + app.version_text
                color: MUTED
                font_size: "12sp"
                size_hint_y: None
                height: dp(20)
"""


class Hideable(BoxLayout):
    """Contenedor que se oculta con opacity 0 / altura 0. Mientras está oculto NO recibe
    toques: en Kivy un widget desactivado se queda con los toques que caen encima, y el
    contenido de una tarjeta plegada sigue ocupando sitio sobre los botones visibles."""

    def _hidden(self):
        return self.opacity == 0 or self.height <= 0

    def on_touch_down(self, touch):
        return False if self._hidden() else super().on_touch_down(touch)

    def on_touch_move(self, touch):
        return False if self._hidden() else super().on_touch_move(touch)

    def on_touch_up(self, touch):
        return False if self._hidden() else super().on_touch_up(touch)


class Card(Hideable):
    """Tarjeta blanca (estilo en el KV)."""


class RoundButton(Button):
    """Botón redondeado (estilo mi-router): `bg` y `radius` se usan en el canvas del KV."""
    bg = ListProperty([0.180, 0.620, 0.310, 1])
    radius = NumericProperty(dp(14))


def _unlock_file():
    """Almacenamiento privado de la app: Android lo borra al desinstalarla (y la copia de
    seguridad está desactivada en buildozer.spec, así que no vuelve al reinstalar)."""
    app = App.get_running_app()
    return os.path.join(app.user_data_dir if app else ".", "desbloqueo_tecnico")


def _load_unlock() -> bool:
    try:
        with open(_unlock_file()) as fh:
            return fh.read().strip() == "1"
    except OSError:
        return False


def _save_unlock() -> None:
    try:
        with open(_unlock_file(), "w") as fh:
            fh.write("1")
    except OSError:
        pass


def _login_file():
    app = App.get_running_app()
    return os.path.join(app.user_data_dir if app else ".", "inicio_sesion.json")


def _load_login() -> dict:
    """Datos de la última sesión correcta (IP, marca, usuario y contraseña de la etiqueta).
    Están en el almacenamiento privado de la app: otras apps no pueden leerlo y se
    borra al desinstalar (la copia de seguridad está desactivada)."""
    try:
        with open(_login_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_login(data: dict) -> None:
    try:
        with open(_login_file(), "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except OSError:
        pass


def _clear_login() -> None:
    try:
        os.remove(_login_file())
    except OSError:
        pass


def _clear_unlock() -> None:
    try:
        os.remove(_unlock_file())
    except OSError:
        pass


def open_in_browser(url: str) -> None:
    """Navegador del sistema (Android: Intent ACTION_VIEW; escritorio: webbrowser)."""
    if "ANDROID_ARGUMENT" in os.environ or "ANDROID_PRIVATE" in os.environ:
        from jnius import autoclass
        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    else:
        import webbrowser
        webbrowser.open(url)


def _wrap_label(text, color=TEXT, font_size="15sp", halign="left"):
    lbl = Label(text=text, color=color, font_size=font_size, halign=halign, valign="middle", size_hint_y=None)
    lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
             texture_size=lambda w, v: setattr(w, "height", v[1] + dp(2)))
    return lbl


def own_ip(host: str) -> str:
    """IP de este teléfono en la red de la ONU (sin enviar nada)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host.split(":")[0], 80))
            return s.getsockname()[0]
    except OSError:
        return ""


class Root(BoxLayout):
    busy = BooleanProperty(False)
    connected = BooleanProperty(False)
    can_wifi = BooleanProperty(False)
    can_rename = BooleanProperty(True)
    can_block = BooleanProperty(True)
    unlocked = BooleanProperty(False)   # modo técnico: no verifica el proveedor (hasta desinstalar)
    has_saved = BooleanProperty(False)  # hay usuario/contraseña guardados
    session_text = StringProperty("")
    devices_open = BooleanProperty(False)
    show_current = BooleanProperty(False)   # «Mostrar contraseña actual» del Wi‑Fi
    main_view = BooleanProperty(False)   # sesión abierta y pantalla principal (no la de equipos)
    update_version = StringProperty("")
    update_notes = StringProperty("")
    update_status = StringProperty("")
    updating = BooleanProperty(False)
    wifi_note = StringProperty("")
    wifi_diag = StringProperty("")
    devices_note = StringProperty("")
    status = StringProperty("Conéctate al Wi‑Fi de tu ONU y escribe el usuario y la contraseña de la etiqueta.")
    status_color = ListProperty(list(MUTED))

    def __init__(self, **kw):
        super().__init__(**kw)
        self.conn = None
        self.net_rows = []   # (nombre, clave, repetir, WifiNetwork)
        self._current_labels = []
        self.my_ip = ""
        self.ids.host.text = suggest_host()
        self.unlocked = _load_unlock()
        saved = _load_login()
        if saved.get("password"):
            self.ids.host.text = saved.get("host") or self.ids.host.text
            if saved.get("brand") in self.ids.brand.values:
                self.ids.brand.text = saved["brand"]
            self.ids.user.text = saved.get("user", "")
            self.ids.admin.text = saved["password"]
            self.has_saved = True
            self.status = "Tus datos están guardados: pulsa Conectar."
        self.update_info = None
        self._installer = None
        self._connecting = None
        self._downloaded = ""
        Clock.schedule_once(lambda *_: self.check_updates(), 1.5)

    # --- utilidades --------------------------------------------------------
    def _run(self, work, on_ok, busy_text="Trabajando…"):
        """Ejecuta `work` fuera del hilo de la interfaz para no congelar la app."""
        self.busy = True
        self._msg(busy_text, ok=None)

        def target():
            try:
                result = work()
            except CaptchaRequired as e:      # la ONU pide el código de la imagen
                self._captcha(e, lambda: self._run(work, on_ok, busy_text))
            except WrongPassword as e:        # usuario o contraseña de la ONU incorrectos
                self._wrong_password(str(e))
            except (OnuError, ValueError) as e:
                self._done(None, str(e))
            except Exception as e:  # red caída, tiempo agotado, respuesta inesperada
                self._done(None, f"No se pudo comunicar con la ONU: {e.__class__.__name__}. "
                                 "Revisa que sigas conectado a su Wi‑Fi.")
            else:
                self._done(lambda: on_ok(result), None)

        threading.Thread(target=target, daemon=True).start()

    def share_diagnostic(self, error="", extra=""):
        """Junta la página de inicio de la ONU (sin la contraseña) y abre «Compartir».
        `extra`: resumen del panel ya iniciado (valores tapados) cuando no se encontró el Wi‑Fi."""
        host, brand, user = self.ids.host.text.strip(), self.ids.brand.text, self.ids.user.text.strip()
        version = App.get_running_app().version_text

        def work():
            if extra:
                return (f"MaxsFibra {version} · diagnóstico de ONU\nDirección: {host} · Marca: {brand}\n"
                        f"Error: {error}\n\n{extra}")
            return diagnose.collect(host, brand=brand, username=user, error=error, version=version)

        def done(text):
            try:
                diagnose.share_text(text)
                if not on_android():
                    self._msg("Diagnóstico copiado al portapapeles.", ok=True)
            except Exception as e:
                self._msg(f"No se pudo compartir ({e.__class__.__name__}).", ok=False)

        self._run(work, done, "Preparando el diagnóstico…")

    @mainthread
    def _captcha(self, err, retry):
        """Muestra la imagen del código de verificación y reintenta con lo que escriba el cliente."""
        self.busy = False
        conn = self._captcha_conn()
        self._msg(str(err), ok=False if err.wrong else None)
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(_wrap_label(str(err), halign="center"))
        shown = False
        if err.image:
            try:
                from io import BytesIO
                from kivy.core.image import Image as CoreImage
                tex = CoreImage(BytesIO(err.image), ext=err.ext).texture
                h = dp(70)
                w = min(dp(260), h * tex.width / max(tex.height, 1))
                holder = AnchorLayout(size_hint_y=None, height=h + dp(8))
                img = KivyImage(texture=tex, size_hint=(None, None), size=(w, h), allow_stretch=True)
                holder.add_widget(img)
                box.add_widget(holder)
                shown = True
            except Exception:
                shown = False
        if not shown:
            box.add_widget(_wrap_label("No se pudo mostrar la imagen del código: toca «Otro código».",
                                       halign="center"))
        field = Factory.Field(hint_text="Escribe el código de la imagen", multiline=False)
        box.add_widget(field)
        popup = Popup(title="Código de verificación", content=box, size_hint=(0.92, None), auto_dismiss=False)

        def send(*_):
            code = field.text.strip()
            if not code:
                field.hint_text = "Escribe el código antes de continuar"
                return
            popup.dismiss()
            if conn is not None:
                conn.captcha = code
            retry()

        def other(*_):
            popup.dismiss()
            if conn is not None:
                conn.captcha = ""
            retry()

        def cancel(*_):
            popup.dismiss()
            if conn is not None and conn is not self.conn:
                disconnect(conn)
            self._msg("Inicio de sesión cancelado.", ok=None)

        field.bind(on_text_validate=send)
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        go = RoundButton(text="Ingresar", bg=GREEN)
        go.bind(on_release=send)
        again = RoundButton(text="Otro código", bg=SOFT, color=DARK)
        again.bind(on_release=other)
        row.add_widget(go)
        row.add_widget(again)
        box.add_widget(row)
        close = RoundButton(text="Cancelar", size_hint_y=None, height=dp(44), bg=GREY)
        close.bind(on_release=cancel)
        box.add_widget(close)
        box.bind(height=lambda *_: setattr(popup, "height", box.height + dp(92)))
        popup.height = box.height + dp(92)
        popup.open()
        Clock.schedule_once(lambda *_: setattr(field, "focus", True), 0.3)

    def _captcha_conn(self):
        """La conexión que está pidiendo el código (la de la sesión o la del «Conectar» en curso)."""
        return self.conn if self.conn is not None and self.conn.pending is not None else self._connecting

    @mainthread
    def _wrong_password(self, detail):
        self.busy = False
        self._msg("Contraseña incorrecta: revisa el usuario y la contraseña de la etiqueta.", ok=False)
        extra = ""
        low = detail.lower()
        if "intento" in low or "bloque" in low:
            extra = "\n\nCuidado: tras varios intentos fallidos la ONU se bloquea unos minutos."
        if "una sola sesión" in low:
            extra += "\n\nSi tienes el panel de la ONU abierto en el navegador, ciérralo."
        self._alert("Contraseña incorrecta",
                    "El usuario o la contraseña de la ONU no son correctos.\n\n"
                    "Revisa los datos de la etiqueta de tu ONU (usuario y contraseña de acceso web, "
                    "no la clave del Wi‑Fi) y vuelve a intentar." + extra, center=True)

    @mainthread
    def _done(self, callback, error):
        self.busy = False
        if error:
            self._msg(error, ok=False)
            if error == ISP_MESSAGE:
                self._alert("Sin conexión con el proveedor", error, phones=ISP_PHONES, center=True)
            else:
                self._alert("No se pudo completar", error, panel=not self.connected,
                            diag=not self.connected)
        else:
            callback()

    def _alert(self, title, text, panel=False, phones=(), center=False, diag=False):
        """Ventana de mensaje. `phones`: botones de WhatsApp; `panel`: abrir el panel web."""
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(_wrap_label(text, halign="center" if center else "left"))
        popup = Popup(title=title, content=box, size_hint=(0.9, None))
        for number in phones:                     # WhatsApp a cada número (Perú: +51)
            pretty = f"{number[:3]} {number[3:6]} {number[6:]}"
            chat = RoundButton(text=f"WhatsApp {pretty}", size_hint_y=None, height=dp(48),
                               bg=(0.145, 0.827, 0.400, 1))
            url = f"https://wa.me/51{number}?text={quote(WHATSAPP_TEXT)}"
            chat.bind(on_release=lambda *_, u=url: open_in_browser(u))
            box.add_widget(chat)
        if diag:
            share = RoundButton(text="Compartir diagnóstico", size_hint_y=None, height=dp(48), bg=SOFT,
                                color=DARK)
            share.bind(on_release=lambda *_: (popup.dismiss(), self.share_diagnostic(text)))
            box.add_widget(share)
        if panel:
            web = RoundButton(text="Abrir panel de la ONU", size_hint_y=None, height=dp(48),
                              bg=SOFT, color=DARK)
            web.bind(on_release=lambda *_: (popup.dismiss(), self.open_panel()))
            box.add_widget(web)
        ok = RoundButton(text="Entendido", size_hint_y=None, height=dp(48), bg=BLUE)
        ok.bind(on_release=lambda *_: popup.dismiss())
        box.add_widget(ok)
        box.bind(height=lambda *_: setattr(popup, "height", box.height + dp(92)))
        popup.height = box.height + dp(92)
        self._last_alert = popup
        popup.open()

    def open_panel(self):
        """Abre el panel web de la ONU (la IP escrita) en el navegador del celular."""
        host = (self.conn.host if self.connected and self.conn else self.ids.host.text).strip()
        if not host:
            self._alert("Abrir panel", "Escribe primero la IP de la ONU.")
            return
        url = host if host.startswith("http") else f"http://{host}"
        try:
            open_in_browser(url)
            self._msg(f"Abriendo {url} en el navegador…", ok=None)
        except Exception as e:
            self._alert("Abrir panel", f"No se pudo abrir el navegador: {e}")

    def ask_unlock(self):
        """Contraseña de técnico: permite usar la app sin verificar el proveedor."""
        if self.unlocked:
            self._ask_lock()
            return
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        box.add_widget(_wrap_label("Escribe la contraseña de desbloqueo.", color=MUTED,
                                   font_size="14sp"))
        field = TextInput(password=True, multiline=False, hint_text="contraseña de desbloqueo",
                          size_hint_y=None, height=dp(48), font_size="16sp", padding=[dp(12), dp(13)])
        box.add_widget(field)
        error = _wrap_label("", color=(1, 0.45, 0.4, 1), font_size="13sp")
        box.add_widget(error)
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        popup = Popup(title="Desbloquear", content=box, size_hint=(0.88, None), height=dp(290),
                      auto_dismiss=True)
        cancel = RoundButton(text="Cancelar", bg=GREY)
        ok = RoundButton(text="Desbloquear", bg=BLUE)

        def try_unlock(*_):
            if check_unlock_password(field.text):
                self.unlocked = True
                _save_unlock()
                popup.dismiss()
                self._msg("Modo técnico activo: la app no verificará el proveedor.", ok=True)
            else:
                field.text = ""
                error.text = "Contraseña incorrecta."

        cancel.bind(on_release=lambda *_: popup.dismiss())
        ok.bind(on_release=try_unlock)
        field.bind(on_text_validate=try_unlock)
        row.add_widget(cancel)
        row.add_widget(ok)
        box.add_widget(row)
        self._unlock_popup, self._unlock_field, self._unlock_ok = popup, field, ok
        popup.open()

    def _ask_lock(self):
        """Modo técnico activo: ofrecer salir de él."""
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(_wrap_label("El modo técnico está activo en este celular: la app no verifica la "
                                   "conexión con el proveedor. ¿Quieres salir del modo técnico?"))
        popup = Popup(title="Modo técnico", content=box, size_hint=(0.9, None))
        out = RoundButton(text="Salir del modo técnico", size_hint_y=None, height=dp(48), bg=RED)
        keep = RoundButton(text="Seguir en modo técnico", size_hint_y=None, height=dp(48), bg=SOFT, color=DARK)

        def lock(*_):
            popup.dismiss()
            self.exit_tech_mode()

        out.bind(on_release=lock)
        keep.bind(on_release=lambda *_: popup.dismiss())
        box.add_widget(out)
        box.add_widget(keep)
        box.bind(height=lambda *_: setattr(popup, "height", box.height + dp(92)))
        popup.height = box.height + dp(92)
        self._lock_popup, self._lock_out = popup, out
        popup.open()

    def exit_tech_mode(self):
        _clear_unlock()
        self.unlocked = False
        self._msg("Saliste del modo técnico: la app vuelve a verificar el proveedor.", ok=None)

    def exit_app(self):
        """Cierra la app (en Android termina la actividad)."""
        if self.busy:
            self._msg("Espera a que termine la operación en curso para salir.", ok=False)
            return
        App.get_running_app().stop()

    def _msg(self, text, ok=True):
        self.status_color = {True: list(DARK), False: list(RED), None: list(MUTED)}[ok]
        self.status = text

    def on_brand(self, text):
        key = BRAND_KEYS.get(text)
        self.ids.user.hint_text = USER_HINTS.get(key, "Usuario de la etiqueta (déjalo vacío si no sabes)")

    # --- conectar ----------------------------------------------------------
    def do_connect(self):
        self.connected = self.can_wifi = self.devices_open = False
        self.ids.nets.clear_widgets()
        self.ids.devs.clear_widgets()
        self.net_rows = []
        self._current_labels = []
        self.show_current = False
        disconnect(self._connecting)
        conn = Connection(self.ids.host.text, BRAND_KEYS[self.ids.brand.text], self.ids.user.text,
                          self.ids.admin.text)
        self._connecting = conn
        self.my_ip = own_ip(conn.host)
        skip_isp = self.unlocked

        def work():
            if not skip_isp and conn.pending is None:   # al reintentar con el código no se repite
                self._progress("Verificando conexión con el proveedor…")
                if not isp_reachable():
                    raise OnuError(ISP_MESSAGE)
            self._progress("Conectando con la ONU…")
            return connect(conn)

        self._run(work, lambda ov: self._show(conn, ov), "Verificando conexión con el proveedor…")

    @mainthread
    def _progress(self, text):
        self._msg(text, ok=None)

    def _show(self, conn, ov):
        self.conn = conn
        self._connecting = None
        self.ids.user.text = conn.username
        self.wifi_note = ov.wifi_note
        self.wifi_diag = ov.wifi_diag
        self.devices_note = ov.devices_note
        for n in ov.networks:
            # Cada red con su nombre y sus propios casilleros de clave (sin casilla para
            # apagar la red: la app nunca desactiva el Wi‑Fi).
            box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6),
                            padding=(0, dp(4), 0, dp(6)))
            box.bind(minimum_height=box.setter("height"))
            def small(text, top=0):
                lb = Label(text=text, size_hint_y=None, height=dp(20) + top, font_size="13sp", bold=True,
                           color=TEXT, halign="left", valign="bottom")
                lb.bind(size=lb.setter("text_size"))
                return lb
            title = Label(text=f"Red {n.band}", size_hint_y=None, height=dp(28), font_size="16sp",
                          bold=True, color=DARK, halign="left", valign="middle")
            title.bind(size=title.setter("text_size"))
            box.add_widget(title)
            fixed = not ov.can_rename or n.extra.get("no_rename")
            ti = Factory.Field(text=n.ssid, hint_text=f"Nombre de la red {n.band}", readonly=bool(fixed))
            if fixed:
                ti.background_color = (0.93, 0.95, 0.92, 1)
            pw = Factory.Field(password=True, hint_text="Nueva contraseña (8 a 63 caracteres)")
            cf = Factory.Field(password=True, hint_text="Repite la nueva contraseña")
            box.add_widget(small("Nombre de la red"))
            box.add_widget(ti)
            psk = n.extra.get("psk") or ""
            cur = Label(text="", size_hint_y=None, height=0, opacity=0, font_size="15sp", markup=True,
                        color=DARK, halign="left", valign="middle")
            cur.bind(size=cur.setter("text_size"))
            cur.psk = psk
            box.add_widget(cur)
            self._current_labels.append(cur)
            box.add_widget(small(f"Contraseña de la red {n.band}", top=dp(4)))
            box.add_widget(pw)
            box.add_widget(cf)
            self.ids.nets.add_widget(box)
            self.net_rows.append((ti, pw, cf, n))
        self.can_wifi = bool(ov.networks)
        self.can_rename = ov.can_rename
        self.can_block = ov.can_block
        self._show_devices(ov.devices)
        self.connected = True
        self.session_text = f"Conectado a tu ONU {conn.brand_name} · {conn.host}"
        self._msg(f"Conectado a tu ONU {conn.brand_name}.")
        # Guardar los datos que funcionaron para no tener que escribirlos otra vez.
        _save_login({"host": self.ids.host.text.strip(), "brand": self.ids.brand.text,
                     "user": conn.username, "password": conn.password})
        self.has_saved = True

    # --- actualizaciones (panel «APP Max Fibra») -----------------------------
    def check_updates(self):
        current = App.get_running_app().version_text
        sha = installed_apk_sha256 if on_android() else None
        threading.Thread(target=lambda: self._got_update(check_update(current, installed_sha=sha)),
                         daemon=True).start()

    @mainthread
    def _got_update(self, info):
        if info is None:
            return
        self.update_info = info
        self.update_version = info.version
        self.update_notes = info.notes
        if info.mandatory:
            self._mandatory_popup()

    def _mandatory_popup(self):
        info = self.update_info
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        text = f"Hay una actualización obligatoria (versión {info.version}). Instálala para seguir usando la app."
        if info.notes:
            text += "\n\n" + info.notes
        box.add_widget(_wrap_label(text, halign="center"))
        popup = Popup(title="Actualización obligatoria", content=box, size_hint=(0.9, None), auto_dismiss=False)
        go = RoundButton(text="Actualizar", size_hint_y=None, height=dp(48), bg=GREEN)
        go.bind(on_release=lambda *_: self.do_update())
        self.bind(update_status=lambda *_: setattr(go, "text", self.update_status or "Actualizar"))
        out = RoundButton(text="Salir de la aplicación", size_hint_y=None, height=dp(48), bg=SOFT, color=DARK)
        out.bind(on_release=lambda *_: App.get_running_app().stop())
        box.add_widget(go)
        box.add_widget(out)
        box.bind(height=lambda *_: setattr(popup, "height", box.height + dp(92)))
        popup.height = box.height + dp(92)
        self._update_popup = popup
        popup.open()

    def do_update(self):
        info = self.update_info
        if info is None or self.updating:
            return
        if not on_android():
            open_in_browser(info.url)
            return
        try:
            if self._installer is None:
                self._installer = AndroidInstaller()
            inst = self._installer
            if not inst.can_install():
                self._alert("Permiso necesario",
                            "Para actualizar, permite que MaxsFibra instale apps: en la pantalla que se abre, "
                            "activa «Permitir de esta fuente», vuelve a la app y toca Actualizar otra vez.")
                inst.ask_install_permission()
                return
        except Exception as e:
            self._update_failed(f"No se pudo preparar la instalación ({e.__class__.__name__}).")
            return
        dest = os.path.join(App.get_running_app().user_data_dir,
                            "MaxsFibra-v%s.apk" % "".join(c for c in info.version if c.isalnum() or c in "._-"))
        if self._downloaded == dest and os.path.exists(dest):      # ya descargada: solo instalar
            self._install(dest)
            return
        self.updating = True
        self.update_status = "Descargando… 0 %"

        @mainthread
        def progress(done, total):
            if total:
                self.update_status = f"Descargando… {done * 100 // total} %  ({done / 1048576:.1f} de {total / 1048576:.1f} MB)"
            else:
                self.update_status = f"Descargando… {done / 1048576:.1f} MB"

        @mainthread
        def finished(path, error):
            self.updating = False
            if error:
                self._update_failed(error)
                return
            self._downloaded = path
            self._install(path)

        def work():
            try:
                for old in os.listdir(os.path.dirname(dest)):      # limpiar APK de versiones viejas
                    if old.startswith(("MaxsFibra-v", "MaxsOnu-v")) and old.endswith(".apk") and old != os.path.basename(dest):
                        try:
                            os.remove(os.path.join(os.path.dirname(dest), old))
                        except OSError:
                            pass
                finished(download_apk(info, dest, progress), None)
            except DownloadError as e:
                finished(None, str(e))
            except Exception as e:
                finished(None, f"No se pudo descargar ({e.__class__.__name__}).")

        threading.Thread(target=work, daemon=True).start()

    def _install(self, path):
        self.update_status = "Instalando…"
        try:
            self._installer.install(path)
            self.update_status = "Instalar actualización"
            self._msg("Descarga completa. Confirma «Actualizar» en la ventana de Android.", ok=True)
        except Exception as e:
            self._update_failed(f"No se pudo abrir el instalador ({e.__class__.__name__}).")

    def _update_failed(self, reason):
        self.updating = False
        self.update_status = "Reintentar actualización"
        info = self.update_info
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(_wrap_label(reason + "\n\nPuedes reintentar o descargarla con el navegador "
                                   "(al terminar, toca el archivo para instalarlo).", halign="center"))
        popup = Popup(title="No se pudo actualizar", content=box, size_hint=(0.9, None))
        again = RoundButton(text="Reintentar", size_hint_y=None, height=dp(48), bg=GREEN)
        again.bind(on_release=lambda *_: (popup.dismiss(), self.do_update()))
        web = RoundButton(text="Descargar con el navegador", size_hint_y=None, height=dp(48), bg=SOFT, color=DARK)
        web.bind(on_release=lambda *_: (popup.dismiss(), open_in_browser(info.url)))
        close = RoundButton(text="Cerrar", size_hint_y=None, height=dp(48), bg=GREY)
        close.bind(on_release=lambda *_: popup.dismiss())
        for w in (again, web, close):
            box.add_widget(w)
        box.bind(height=lambda *_: setattr(popup, "height", box.height + dp(92)))
        popup.height = box.height + dp(92)
        popup.open()

    def on_show_current(self, *_):
        for lb in self._current_labels:
            if self.show_current:
                lb.text = (f"Contraseña actual: [b]{_esc(lb.psk)}[/b]" if lb.psk else
                           "Contraseña actual: [i]esta ONU no la informa[/i]")
                lb.height, lb.opacity = dp(26), 1
            else:
                lb.text, lb.height, lb.opacity = "", 0, 0

    def on_connected(self, *_):
        self.main_view = self.connected and not self.devices_open

    def on_devices_open(self, *_):
        self.main_view = self.connected and not self.devices_open
        Clock.schedule_once(lambda *_: self._scroll_top(), 0.05)

    def _scroll_top(self):
        sv = next((w for w in self.walk() if isinstance(w, ScrollView)), None)
        if sv is not None:
            sv.scroll_y = 1

    def open_devices(self):
        """Pantalla aparte para bloquear equipos (Regresar vuelve a la principal)."""
        self.devices_open = True

    def close_devices(self):
        self.devices_open = False

    def logout(self):
        """Vuelve a la tarjeta 1 (los datos guardados se conservan)."""
        if self.busy:
            return
        conn = self.conn
        threading.Thread(target=lambda: disconnect(conn), daemon=True).start()
        self.connected = self.can_wifi = self.devices_open = False
        self.conn = None
        self.ids.nets.clear_widgets()
        self.ids.devs.clear_widgets()
        self.net_rows = []
        self._current_labels = []
        self.show_current = False
        self._msg("Sesión cerrada. Revisa los datos y pulsa Conectar.", ok=None)

    def forget_login(self):
        _clear_login()
        self.has_saved = False
        self.ids.user.text = self.ids.admin.text = ""
        self._msg("Se borraron el usuario y la contraseña guardados.", ok=None)

    # --- Wi-Fi -------------------------------------------------------------
    def show_passwords(self, show):
        for _, pw, cf, _ in self.net_rows:
            pw.password = cf.password = not show

    def do_change(self):
        if App.get_running_app().wifi_blocked:
            App.get_running_app().blocked_popup()
            return
        items = [(n, ti.text.strip(), pw.text, cf.text) for ti, pw, cf, n in self.net_rows]
        if not items:
            return
        conn = self.conn
        self._run(lambda: change_wifi_each(conn, items), self._changed, "Guardando en la ONU…")

    def _changed(self, result):
        for lb, (_ti, _pw, _cf, n) in zip(self._current_labels, self.net_rows):
            lb.psk = n.extra.get("psk") or lb.psk      # la contraseña nueva pasa a ser la actual
        self.on_show_current()
        for ti, pw, cf, n in self.net_rows:
            pw.text = cf.text = ""
            if ti.text.strip():
                n.ssid = ti.text.strip()
        # Reconectar este celular con los datos nuevos para no perder la conexión.
        try:
            hint = save_and_connect(result.creds)
        except Exception as e:   # sin permiso, API no disponible…
            hint = f"No se pudo reconectar automáticamente ({e.__class__.__name__})."
        if not hint:
            hint = "Conéctate a la red con los datos nuevos desde Ajustes > Wi‑Fi."
        self._msg(result.message + " " + hint, ok=True)

    # --- equipos -----------------------------------------------------------
    def _show_devices(self, devices):
        box = self.ids.devs
        box.clear_widgets()
        if not devices:
            box.add_widget(Label(text="No hay equipos conectados.", size_hint_y=None, height=dp(36),
                                 color=MUTED))
            return
        for d in devices:
            mine = bool(self.my_ip) and d.ip == self.my_ip
            title = d.name or "Equipo sin nombre"
            if mine:
                title += "  (este celular)"
            net = _net_label(d.interface)
            detail = " · ".join(x for x in (d.ip, d.mac) if x)
            if d.blocked:
                detail = "BLOQUEADO · " + detail
            row = BoxLayout(size_hint_y=None, height=dp(80), spacing=dp(8), padding=[0, dp(4)])
            lbl = Label(text=f"[b]{_esc(title)}[/b]\n[size=14sp][b][color=3f9142]{_esc(net)}[/color][/b][/size]"
                             f"\n[size=12sp][color=6b7a70]{_esc(detail)}[/color][/size]",
                        markup=True, halign="left", valign="middle", color=TEXT)
            lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
            row.add_widget(lbl)
            if mine and not d.blocked:
                # El celular donde está la app no se puede bloquear: perdería la conexión.
                row.add_widget(Label(text="Este celular", size_hint_x=None, width=dp(118), bold=True,
                                     font_size="14sp", color=DARK))
            elif self.can_block:
                btn = RoundButton(text="Desbloquear" if d.blocked else "Bloquear", size_hint_x=None,
                                  width=dp(118), bg=GREEN if d.blocked else RED, font_size="15sp",
                                  size_hint_y=None, height=dp(50), pos_hint={"center_y": 0.5})
                btn.bind(on_release=lambda _b, dev=d, m=mine: self._ask(dev, m))
                row.add_widget(btn)
            box.add_widget(row)

    def _ask(self, dev, mine):
        if self.busy:
            return
        name = dev.name or dev.mac
        if dev.blocked:
            text = f"¿Permitir de nuevo el acceso a {name}?"
        elif mine:
            self._alert("No permitido", "Ese equipo es este celular: no se puede bloquear desde la app.")
            return
        else:
            text = f"¿Bloquear a {name}? No podrá usar tu Wi‑Fi hasta que lo desbloquees."
        content = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12))
        msg = Label(text=text, halign="left", valign="top", color=TEXT)
        msg.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        buttons = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(10))
        popup = Popup(title="Confirmar", content=content, size_hint=(0.9, None), height=dp(260),
                      auto_dismiss=True)
        no = RoundButton(text="Cancelar", bg=GREY)
        yes = RoundButton(text="Desbloquear" if dev.blocked else "Bloquear", bg=GREEN if dev.blocked else RED)
        no.bind(on_release=lambda *_: popup.dismiss())
        yes.bind(on_release=lambda *_: (popup.dismiss(), self._toggle(dev)))
        buttons.add_widget(no)
        buttons.add_widget(yes)
        content.add_widget(msg)
        content.add_widget(buttons)
        popup.open()

    def _toggle(self, dev):
        conn = self.conn
        action = unblock if dev.blocked else block
        verb = "desbloqueado" if dev.blocked else "bloqueado"
        name = dev.name or dev.mac

        def ok(devices):
            self._show_devices(devices)
            self._msg(f"{name} {verb}.")

        my_ip = self.my_ip
        self._run(lambda: action(conn, dev, own_ip=my_ip) if action is block else action(conn, dev), ok,
                  "Aplicando en la ONU…")

    def do_refresh(self):
        conn = self.conn

        def ok(devices):
            self._show_devices(devices)
            self._msg("Lista actualizada.")

        self._run(lambda: list_devices(conn), ok, "Leyendo equipos…")


def _net_label(interface: str) -> str:
    """Por qué red está conectado el equipo, en palabras del cliente."""
    i = (interface or "").replace(" ", "").lower()
    if i.startswith("2.4"):
        return "Conectado a la red 2.4 GHz"
    if i.startswith("5"):
        return "Conectado a la red 5 GHz"
    if i in ("cable", "lan") or i.startswith("lan") or i.startswith("eth"):
        return "Conectado por cable"
    if interface:
        return f"Conectado por {interface}"
    return "Red desconocida (equipo bloqueado)"


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


def system_bar_heights() -> tuple[int, int]:
    """(alto barra de estado, alto barra de navegación) en píxeles; (0, 0) fuera de Android
    o en Android < 15, donde el sistema ya deja ese espacio."""
    if not on_android():
        return 0, 0
    try:
        from jnius import autoclass
        if autoclass("android.os.Build$VERSION").SDK_INT < 35:
            return 0, 0
        res = autoclass("org.kivy.android.PythonActivity").mActivity.getResources()

        def dimen(name):
            i = res.getIdentifier(name, "dimen", "android")
            return int(res.getDimensionPixelSize(i)) if i > 0 else 0

        return dimen("status_bar_height"), dimen("navigation_bar_height")
    except Exception:                                  # noqa: BLE001
        return 0, 0


class Home(BoxLayout):
    """Pantalla de inicio: elegir entre el Wi‑Fi de la ONU y el portal de clientes."""


class OnuApp(App):
    title = "MaxsFibra"
    version_text = VERSION
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
    onu = ObjectProperty(None, allownone=True)      # parte del Wi‑Fi (Root)
    portal = ObjectProperty(None, allownone=True)   # portal de clientes (se crea al abrirlo)
    servicio_cortado = BooleanProperty(False)       # según RedPanel (último estado conocido)
    wifi_blocked = BooleanProperty(False)           # cortado y sin modo técnico
    portal_logged = BooleanProperty(False)          # el cliente ingresó con DNI y celular
    access_ok = BooleanProperty(False)              # ingresó, o modo técnico activo

    def build(self):
        Builder.load_string(KV)
        portal_ui.load_kv()
        self.sm = ScreenManager(transition=SlideTransition(duration=0.18))
        self.onu = Root()                            # busca actualizaciones al abrir la app
        for name, widget in (("home", Home()), ("onu", self.onu)):
            s = Screen(name=name)
            s.add_widget(widget)
            self.sm.add_widget(s)
        Window.bind(on_keyboard=self._on_key)
        root = self._edge_to_edge(self.sm)
        # Servicio cortado en RedPanel => «Mi Wi‑Fi» deshabilitado (salvo modo técnico)
        self.onu.bind(unlocked=self._update_block)
        self.bind(servicio_cortado=self._update_block)
        estado = Portal(self.user_data_dir)
        # Ingreso obligatorio al abrir la app (vincula el celular con el cliente de RedPanel)
        self.portal_logged = estado.hay_sesion()
        self.onu.bind(unlocked=self._update_access)
        self.bind(portal_logged=self._update_access)
        self._update_access()
        self.servicio_cortado = estado.estado_guardado() == "cortado"
        threading.Thread(target=lambda: self._set_cortado(estado.consultar_estado() == "cortado"),
                         daemon=True).start()
        self._update_block()
        return root

    def _edge_to_edge(self, content):
        """Android 15+ (API 35+) dibuja la app detrás de la barra de estado y de navegación:
        se reserva ese espacio arriba y abajo para que nada quede tapado."""
        top, bottom = system_bar_heights()
        if not top and not bottom:
            return content
        box = BoxLayout(orientation="vertical")
        for h, color in ((top, DARK), (None, None), (bottom, (1, 1, 1, 1))):
            if h is None:
                box.add_widget(content)
                continue
            bar = Widget(size_hint_y=None, height=h)
            with bar.canvas.before:
                Color(*color)
                r = Rectangle(pos=bar.pos, size=bar.size)
            bar.bind(pos=lambda w, v, r=r: setattr(r, "pos", v), size=lambda w, v, r=r: setattr(r, "size", v))
            box.add_widget(bar)
        return box

    @mainthread
    def _set_cortado(self, value):
        self.servicio_cortado = value

    def _update_access(self, *_):
        was = self.access_ok
        self.access_ok = self.portal_logged or self.onu.unlocked
        if not self.access_ok:
            if self.sm.current != "portal":
                self.open_portal()                   # pantalla de ingreso
        elif not was and self.sm.current == "portal" and not self.portal_logged:
            self.go_home()                           # entró un técnico desde el ingreso

    def _update_block(self, *_):
        self.wifi_blocked = self.servicio_cortado and not self.onu.unlocked
        if self.wifi_blocked and self.tv_open():          # cortado mientras miraba TV: se cierra
            from jnius import autoclass
            autoclass("com.onuchanger.tv.TvPanel").close()

    def blocked_popup(self, que="cambiar el nombre ni la contraseña de tu Wi‑Fi"):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(_wrap_label("Tu servicio está cortado, por eso no puedes " + que + ".\n\nPaga tu deuda en "
                                   "«Mi cuenta» y, cuando el servicio vuelva a estar activo, esta opción se "
                                   "habilita sola.", halign="center"))
        pop = Popup(title="Servicio cortado", content=box, size_hint=(0.9, None), auto_dismiss=True)
        go = RoundButton(text="Ver mi deuda", size_hint_y=None, height=dp(48), bg=GREEN)
        go.bind(on_release=lambda *_: (pop.dismiss(), self.open_portal()))
        close = RoundButton(text="Cerrar", size_hint_y=None, height=dp(44), bg=SOFT, color=DARK)
        close.bind(on_release=lambda *_: pop.dismiss())
        box.add_widget(go)
        box.add_widget(close)
        box.bind(height=lambda *_: setattr(pop, "height", box.height + dp(92)))
        pop.height = box.height + dp(92)
        pop.open()

    def open_url(self, url):
        open_in_browser(url)

    def go_home(self):
        if not self.access_ok:
            return
        self.sm.transition.direction = "right"
        self.sm.current = "home"

    def open_onu(self):
        if not self.access_ok:
            self.open_portal()
            return
        if self.wifi_blocked:
            self.blocked_popup()
            return
        self.sm.transition.direction = "left"
        self.sm.current = "onu"

    def open_portal(self):
        if self.portal is None:
            self.portal = portal_ui.PortalRoot()
            s = Screen(name="portal")
            s.add_widget(self.portal)
            self.sm.add_widget(s)
        else:
            self.portal.on_enter()
        self.sm.transition.direction = "left"
        self.sm.current = "portal"

    def tv_url(self):
        """Página de Cable Maxs: en Android va como asset del APK (android/cablemaxs/)."""
        if platform == "android":
            return "file:///android_asset/cablemaxs/index.html"
        return "file://" + os.path.join(self.directory, "android", "cablemaxs", "index.html")

    def open_tv(self):
        """Cable Maxs (TV en vivo). En Android se abre en un WebView encima de la app;
        con el botón atrás (cuando la página no tiene nada abierto) se vuelve aquí."""
        if not self.access_ok:
            return
        if self.wifi_blocked:
            self.blocked_popup("ver los canales de Cable Maxs")
            return
        url = self.tv_url()
        if platform == "android":
            try:
                from jnius import autoclass
                act = autoclass("org.kivy.android.PythonActivity").mActivity
                autoclass("com.onuchanger.tv.TvPanel").open(act, url)
            except Exception as e:  # noqa: BLE001
                Logger.exception("Cable Maxs: %s", e)
            return
        open_in_browser(url)

    def tv_open(self):
        if platform != "android":
            return False
        try:
            from jnius import autoclass
            return bool(autoclass("com.onuchanger.tv.TvPanel").isOpen())
        except Exception:  # noqa: BLE001
            return False

    def on_pause(self):
        if self.tv_open():
            from jnius import autoclass
            autoclass("com.onuchanger.tv.TvPanel").pause()
        return True

    def on_resume(self):
        if self.tv_open():
            from jnius import autoclass
            autoclass("com.onuchanger.tv.TvPanel").resume()

    def _on_key(self, _window, key, *_):
        if key != 27:                                # 27 = botón atrás de Android / Esc
            return False
        if not self.access_ok:
            return False                             # en el ingreso: atrás cierra la app
        if self.sm.current == "portal" and self.portal is not None and self.portal.back():
            return True
        if self.sm.current != "home":
            self.go_home()
            return True
        return False                                 # en el inicio: Android cierra la app


if __name__ == "__main__":
    OnuApp().run()
