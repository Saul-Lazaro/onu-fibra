"""Pantallas del portal de clientes RedPanel dentro de MaxsFibra (Kivy).

Usa los estilos de main.py (Card, RoundButton, BigButton, SoftButton, Field, Section, Hint),
que ya están registrados cuando se carga este KV.
"""
from __future__ import annotations

import threading
from datetime import date

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.factory import Factory
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, DictProperty, ListProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.widget import Widget

from onuchanger import diagnose
from onuchanger.portal import (Empresa, es_cortado, Portal, PortalError, SessionExpired, consumo_stats, estado_factura, fecha,
                               gb, mensaje_pago, money, texto_recibo, total_deuda, wa_link)

DARK = (0.106, 0.420, 0.208, 1)
GREEN = (0.180, 0.620, 0.310, 1)
LIME = (0.553, 0.776, 0.247, 1)
RED = (0.839, 0.271, 0.271, 1)
AMBER = (0.85, 0.55, 0.08, 1)
TEXT = (0.122, 0.176, 0.141, 1)
MUTED = (0.42, 0.48, 0.44, 1)
SOFT = (0.86, 0.93, 0.83, 1)
TAG = {"red": RED, "amber": AMBER, "gray": MUTED, "green": GREEN}

KV = """
#:import dp kivy.metrics.dp

<PTab@ToggleButton>:
    group: "portal_tabs"
    allow_no_selection: False
    background_normal: ""
    background_down: ""
    background_color: 0, 0, 0, 0
    font_size: "13sp"
    bold: self.state == "down"
    color: (0.106, 0.420, 0.208, 1) if self.state == "down" else (0.42, 0.48, 0.44, 1)
    canvas.before:
        Color:
            rgba: (0.553, 0.776, 0.247, 1) if self.state == "down" else (0, 0, 0, 0)
        Rectangle:
            pos: self.x + self.width * 0.2, self.top - dp(3)
            size: self.width * 0.6, dp(3)

<PortalRoot>:
    orientation: "vertical"
    canvas.before:
        Color:
            rgba: 0.945, 0.969, 0.933, 1
        Rectangle:
            pos: self.pos
            size: self.size

    # ---------- barra superior ----------
    BoxLayout:
        size_hint_y: None
        height: dp(64)
        padding: dp(12), dp(8)
        spacing: dp(8)
        canvas.before:
            Color:
                rgba: 0.106, 0.420, 0.208, 1
            Rectangle:
                pos: self.pos
                size: self.size
        Button:
            text: "Inicio"
            size_hint_x: None
            width: dp(70) if app.access_ok else 0
            opacity: 1 if app.access_ok else 0
            disabled: not app.access_ok
            background_normal: ""
            background_color: 1, 1, 1, 0.16
            color: 1, 1, 1, 1
            bold: True
            font_size: "14sp"
            on_release: app.go_home()
        BoxLayout:
            orientation: "vertical"
            Label:
                text: root.hello
                color: 1, 1, 1, 0.85
                font_size: "13sp"
                text_size: self.size
                halign: "left"
                valign: "bottom"
            Label:
                text: root.title_text
                color: 1, 1, 1, 1
                bold: True
                font_size: "18sp"
                text_size: self.size
                halign: "left"
                valign: "top"
                shorten: True
        Button:
            text: "Actualizar"
            size_hint_x: None
            width: dp(88) if root.logged else 0
            opacity: 1 if root.logged else 0
            disabled: not root.logged or root.busy
            background_normal: ""
            background_color: 1, 1, 1, 0.16
            color: 1, 1, 1, 1
            font_size: "13sp"
            on_release: root.refresh(True)
        Button:
            text: "Salir"
            size_hint_x: None
            width: dp(58) if root.logged else 0
            opacity: 1 if root.logged else 0
            disabled: not root.logged
            background_normal: ""
            background_color: 1, 1, 1, 0.16
            color: 1, 1, 1, 1
            font_size: "13sp"
            on_release: root.ask_logout()

    ScrollView:
        id: scroll
        do_scroll_x: False
        BoxLayout:
            id: body
            orientation: "vertical"
            size_hint_y: None
            height: self.minimum_height
            padding: dp(14), dp(14), dp(14), dp(20)
            spacing: dp(12)

    # ---------- pestañas ----------
    BoxLayout:
        size_hint_y: None
        height: dp(54) if root.logged else 0
        opacity: 1 if root.logged else 0
        disabled: not root.logged
        canvas.before:
            Color:
                rgba: 1, 1, 1, 1
            Rectangle:
                pos: self.pos
                size: self.size
        PTab:
            id: t_inicio
            text: "Inicio"
            state: "down"
            on_release: root.set_tab("inicio")
        PTab:
            id: t_facturas
            text: "Pendientes" + (" (%d)" % root.n_pend if root.n_pend else "")
            on_release: root.set_tab("facturas")
        PTab:
            id: t_recibos
            text: "Pagados"
            on_release: root.set_tab("recibos")
        PTab:
            id: t_consumo
            text: "Consumo"
            on_release: root.set_tab("consumo")
"""


def L(text, size="15sp", color=TEXT, bold=False, halign="left", markup=True, h=None):
    lb = Label(text=text, font_size=size, color=color, bold=bold, halign=halign, valign="middle",
               markup=markup, size_hint_y=None)
    lb.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
    if h is None:
        lb.bind(texture_size=lambda w, v: setattr(w, "height", v[1] + dp(4)))
    else:
        lb.height = h
    return lb


def esc(s) -> str:
    return str(s if s is not None else "").replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


def card(*children, bg=None):
    c = Factory.Card()
    if bg is not None:
        with c.canvas.before:
            Color(*bg)
            rect = RoundedRectangle(pos=c.pos, size=c.size, radius=[dp(18)])
        c.bind(pos=lambda w, v: setattr(rect, "pos", v), size=lambda w, v: setattr(rect, "size", v))
    for ch in children:
        c.add_widget(ch)
    return c


def kv_rows(pairs):
    box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
    box.bind(minimum_height=box.setter("height"))
    for k, v in pairs:
        row = BoxLayout(size_hint_y=None, spacing=dp(8))
        a = L(esc(k), "14sp", MUTED)
        b = L(f"[b]{v}[/b]", "14sp", TEXT, halign="right")
        a.size_hint_x, b.size_hint_x = 0.42, 0.58
        row.add_widget(a)
        row.add_widget(b)
        b.bind(height=lambda w, h, r=row: setattr(r, "height", max(h, dp(24))))
        row.height = dp(24)
        box.add_widget(row)
    return box


def tappable(widget, cb):
    """Toque real sobre la tarjeta: empieza y termina encima, sin deslizar."""
    def down(w, t):
        if w.collide_point(*t.pos):
            t.ud[id(w)] = t.pos

    def up(w, t):
        start = t.ud.get(id(w))
        if start and w.collide_point(*t.pos) and abs(t.pos[0] - start[0]) < dp(10) \
                and abs(t.pos[1] - start[1]) < dp(10):
            cb()
            return True

    widget.bind(on_touch_down=down, on_touch_up=up)
    return widget


def btn(text, cb, bg=GREEN, color=(1, 1, 1, 1), h=48):
    b = Factory.RoundButton(text=text, size_hint_y=None, height=dp(h), font_size="15sp")
    b.bg, b.color = bg, color
    b.bind(on_release=lambda *_: cb())
    return b


class ListRow(BoxLayout):
    """Fila tocable: título, detalle, etiqueta de color y monto a la derecha."""

    def __init__(self, title, sub, tag, tag_color, amount, amount_color, on_tap=None, **kw):
        super().__init__(size_hint_y=None, padding=(dp(14), dp(10)), spacing=dp(8), **kw)
        self.on_tap = on_tap
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._bg = RoundedRectangle(radius=[dp(14)])
            Color(0.80, 0.88, 0.78, 1)
            self._ln = Line(width=dp(1))
        self.bind(pos=self._draw, size=self._draw)
        left = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        left.bind(minimum_height=left.setter("height"))
        left.add_widget(L(f"[b]{esc(title)}[/b]", "15sp"))
        if sub:
            left.add_widget(L(esc(sub), "12sp", MUTED))
        if tag:
            left.add_widget(L(f"[b]{esc(tag)}[/b]", "12sp", tag_color))
        right = L(f"[b]{esc(amount)}[/b]", "16sp", amount_color, halign="right")
        right.size_hint_x = None
        right.width = dp(110)
        self.add_widget(left)
        self.add_widget(right)
        left.bind(height=lambda w, h: setattr(self, "height", h + dp(20)))

    def _draw(self, *_):
        self._bg.pos, self._bg.size = self.pos, self.size
        self._ln.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(14))

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.ud[id(self)] = touch.pos
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        start = touch.ud.get(id(self))
        if self.on_tap and start and self.collide_point(*touch.pos) and not touch.is_mouse_scrolling \
                and abs(touch.pos[0] - start[0]) < dp(10) and abs(touch.pos[1] - start[1]) < dp(10):
            self.on_tap()
            return True
        return super().on_touch_up(touch)


class ConsumoChart(Widget):
    """Barras de descarga y subida de los últimos 12 meses."""
    data = ListProperty([])

    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=dp(210), **kw)
        self._labels = []
        self.bind(pos=self.redraw, size=self.redraw, data=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        for lb in self._labels:
            self.remove_widget(lb)
        self._labels = []
        if not self.data:
            return
        pl, pb, pt = dp(36), dp(24), dp(8)
        w, h = self.width - pl - dp(4), self.height - pb - pt
        mx = max(max(float(d.get("descargaGB") or 0), float(d.get("subidaGB") or 0)) for d in self.data) * 1.1 or 1
        step = w / len(self.data)
        bw = min(dp(10), step / 2.8)
        y0 = self.y + pb
        with self.canvas:
            for f in (0, 0.5, 1):
                Color(0.85, 0.89, 0.85, 1)
                Line(points=[self.x + pl, y0 + h * f, self.right - dp(4), y0 + h * f], width=1)
            for i, d in enumerate(self.data):
                cx = self.x + pl + step * i + step / 2
                a = 0.45 if d.get("parcial") else 1
                dl = float(d.get("descargaGB") or 0) / mx * h
                ul = float(d.get("subidaGB") or 0) / mx * h
                Color(GREEN[0], GREEN[1], GREEN[2], a)
                RoundedRectangle(pos=(cx - bw - dp(1), y0), size=(bw, max(dl, 1)), radius=[dp(2)])
                Color(LIME[0], LIME[1], LIME[2], a)
                RoundedRectangle(pos=(cx + dp(1), y0), size=(bw, max(ul, 1)), radius=[dp(2)])
        for f in (0, 0.5, 1):
            self._add_label(f"{round(mx * f)}", self.x, y0 + h * f - dp(8), pl - dp(4), "right")
        for i, d in enumerate(self.data):
            cx = self.x + pl + step * i
            self._add_label(str(d.get("etiqueta", ""))[:3], cx, self.y + dp(2), step, "center")

    def _add_label(self, text, x, y, w, halign):
        lb = Label(text=text, font_size="10sp", color=MUTED, size=(w, dp(16)), pos=(x, y),
                   text_size=(w, dp(16)), halign=halign, valign="middle")
        self._labels.append(lb)
        self.add_widget(lb)


class PortalRoot(BoxLayout):
    logged = BooleanProperty(False)
    busy = BooleanProperty(False)
    hello = StringProperty("Portal del cliente")
    title_text = StringProperty("Mi cuenta")
    n_pend = 0
    tab = StringProperty("inicio")
    datos = DictProperty({})

    def __init__(self, **kw):
        super().__init__(**kw)
        app = App.get_running_app()
        self.portal = Portal(app.user_data_dir)
        self.empresa = Empresa()
        self.d = None
        self.recibo_anio = ""
        Clock.schedule_once(lambda *_: self._start(), 0)

    # --- arranque -----------------------------------------------------------------
    def _start(self):
        threading.Thread(target=self._load_empresa, daemon=True).start()
        if self.portal.hay_sesion():
            self.logged = True
            self.refresh(False)
        else:
            self.show_login()

    def _load_empresa(self):
        try:
            e = self.portal.empresa()
        except PortalError:
            return
        self.empresa = e

    def on_enter(self):
        """Al entrar desde la pantalla de inicio."""
        if self.logged and self.d is None and not self.busy:
            self.refresh(False)

    # --- helpers ------------------------------------------------------------------
    def body(self):
        b = self.ids.body
        b.clear_widgets()
        self.ids.scroll.scroll_y = 1
        return b

    def _run(self, work, ok, busy_text="Cargando…"):
        if self.busy:
            return
        self.busy = True
        b = self.body() if not self.logged or self.d is None else None
        if b is not None:
            b.add_widget(L(busy_text, "16sp", MUTED, halign="center", h=dp(80)))

        def target():
            try:
                res = work()
            except SessionExpired as e:
                self._done(None, e, expired=True)
            except PortalError as e:
                self._done(None, e)
            except Exception as e:                       # noqa: BLE001
                self._done(None, PortalError(f"Ocurrió un error ({e.__class__.__name__})."))
            else:
                self._done(lambda: ok(res), None)

        threading.Thread(target=target, daemon=True).start()

    @mainthread
    def _done(self, cb, err, expired=False):
        self.busy = False
        if expired:
            self.logged = False
            self.d = None
            App.get_running_app().portal_logged = False
            self.show_login(str(err))
            return
        if err is not None:
            if not self.logged:
                self.show_login(str(err))
            else:
                self.toast(str(err), error=True)
                if self.d is None:
                    b = self.body()
                    b.add_widget(card(L(esc(str(err)), "15sp", RED, halign="center"),
                                      btn("Reintentar", lambda: self.refresh(False))))
            return
        cb()

    def toast(self, text, error=False):
        pop = Popup(title="Aviso" if error else "Listo", size_hint=(0.85, None), height=dp(170),
                    content=L(esc(text), "15sp", TEXT, halign="center"))
        pop.open()
        Clock.schedule_once(lambda *_: pop.dismiss(), 2.6)

    # --- login --------------------------------------------------------------------
    def show_login(self, error=""):
        self.logged = False
        self.hello = "Portal del cliente"
        self.title_text = self.empresa.nombre
        b = self.body()
        app = App.get_running_app()
        if not app.access_ok:                         # primera pantalla de la app: bienvenida
            self.hello = "Bienvenido"
            self.title_text = "MaxsFibra"
            from kivy.uix.image import Image
            logo = Image(source=app.directory + "/logo.png", size_hint_y=None, height=dp(120), fit_mode="contain")
            b.add_widget(logo)
            b.add_widget(L("[b]MaxsFibra[/b]", "24sp", DARK, halign="center"))
            b.add_widget(L("Ingresa con tu DNI y tu celular registrado para usar la app: tu Wi‑Fi y tu cuenta "
                           "quedan vinculados a tu servicio.", "14sp", MUTED, halign="center"))
        else:
            b.add_widget(L(f"[b]{esc(self.empresa.nombre)}[/b]", "22sp", DARK, halign="center"))
            b.add_widget(L("Consulta el estado de tu servicio, tus deudas, recibos y consumo.", "14sp", MUTED,
                           halign="center"))
        user = Factory.Field(hint_text="DNI / RUC", input_filter="int", text=self.portal.usuario)
        pw = Factory.Field(hint_text="Número de celular registrado", input_filter="int", password=True)
        go = btn("Ingresar", lambda: self.do_login(user.text, pw.text, go))
        pw.bind(on_text_validate=lambda *_: self.do_login(user.text, pw.text, go))
        parts = [Factory.Section(text="Ingresa con tus datos"), L("DNI / RUC", "13sp", MUTED), user,
                 L("Celular registrado (es tu contraseña)", "13sp", MUTED), pw]
        if error:
            parts.append(L(f"[b]{esc(error)}[/b]", "14sp", RED, halign="center"))
        c = card(*parts, go)
        b.add_widget(c)
        b.add_widget(L("Si no puedes ingresar, comunícate con tu proveedor para registrar tu DNI y celular.",
                       "12sp", MUTED, halign="center"))
        if not app.access_ok:
            tech = Factory.LinkButton(text="Soy técnico")
            tech.bind(on_release=lambda *_: app.onu.ask_unlock())
            b.add_widget(tech)

    def do_login(self, usuario, clave, button):
        button.text = "Ingresando…"

        def work():
            self.portal.login(usuario, clave)
            return self.portal.cargar()

        def ok(d):
            self.logged = True
            self.tab = "inicio"
            self._show_data(d)
            app = App.get_running_app()
            first = not app.access_ok
            app.portal_logged = True
            if first:
                app.go_home()                    # ya vinculado: a la pantalla de inicio

        self._run(work, ok, "Ingresando…")
        Clock.schedule_once(lambda *_: setattr(button, "text", "Ingresar") if not self.logged else None, 4)

    def ask_logout(self):
        box = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(8))
        box.add_widget(L("Tendrás que ingresar tu DNI y celular nuevamente.", "15sp", TEXT, halign="center"))
        pop = Popup(title="¿Cerrar sesión?", content=box, size_hint=(0.88, None), height=dp(250))

        def go():
            pop.dismiss()
            threading.Thread(target=self.portal.logout, daemon=True).start()
            self.d = None
            App.get_running_app().portal_logged = False
            self.show_login()

        box.add_widget(btn("Cerrar sesión", go, bg=RED))
        box.add_widget(btn("Cancelar", pop.dismiss, bg=SOFT, color=DARK, h=44))
        pop.open()

    # --- datos --------------------------------------------------------------------
    def refresh(self, notify):
        def ok(d):
            self._show_data(d)
            if notify:
                self.toast("Datos actualizados")
        self._run(self.portal.cargar, ok)

    def _show_data(self, d):
        self.d = d
        App.get_running_app().servicio_cortado = es_cortado(d.cliente.get("estado"))
        c = d.cliente
        nombre = str(c.get("nombre") or "").split(" ")[0]
        self.hello = f"Hola, {nombre}" if nombre else "Hola"
        self.n_pend = len(d.pendientes)
        self.ids.t_facturas.text = "Pendientes" + (f" ({self.n_pend})" if self.n_pend else "")
        self.set_tab(self.tab)

    TITLES = {"inicio": "Inicio", "facturas": "Pendientes", "recibos": "Recibos pagados", "consumo": "Consumo"}

    def set_tab(self, t):
        self.tab = t
        for k in ("inicio", "facturas", "recibos", "consumo"):
            self.ids["t_" + k].state = "down" if k == t else "normal"
        self.title_text = self.TITLES[t]
        if self.d is None:
            return
        getattr(self, "_tab_" + t)(self.body())

    # --- pestaña Inicio -------------------------------------------------------------
    def _tab_inicio(self, b):
        d, c = self.d, self.d.cliente
        activo = not es_cortado(c.get("estado"))
        deuda = self._deuda()
        if activo:
            st = card(L("[b]Servicio ACTIVO[/b]", "20sp", (1, 1, 1, 1)),
                      L("Tu internet funciona con normalidad.", "14sp", (1, 1, 1, 0.92)),
                      L(f"Código: [b]{esc(c.get('codigo'))}[/b]    IP: {esc(c.get('ip') or '—')}", "13sp",
                        (1, 1, 1, 0.9)), bg=GREEN)
        else:
            motivo = f"Motivo: {esc(c.get('motivoCorte') or '—')}"
            if c.get("fechaCorte"):
                motivo += f" · desde el {fecha(c.get('fechaCorte'))}"
            st = card(L("[b]Servicio CORTADO[/b]", "20sp", (1, 1, 1, 1)),
                      L(motivo, "14sp", (1, 1, 1, 0.92)),
                      L(f"Paga [b]{money(deuda)}[/b] para reactivar tu servicio.", "14sp", (1, 1, 1, 0.95)),
                      btn("Reportar pago por WhatsApp", lambda: self._wa(
                          f"Hola, soy {c.get('nombre', '')} (código {c.get('codigo', '')}). Quiero pagar para "
                          f"reactivar mi servicio."), bg=(0.6, 0.15, 0.15, 1), h=44), bg=RED)
        b.add_widget(st)
        # ---- deuda: lo primero que ve el cliente ----
        vencidas = sum(1 for f in d.pendientes if f.get("estado") == "vencida")
        if deuda > 0:
            sub = (f"{len(d.pendientes)} recibo(s) pendiente(s)" + (f" · {vencidas} vencido(s)" if vencidas else "")
                   if d.pendientes else "Revisa el detalle en Pendientes")
            b.add_widget(card(L("Tu deuda pendiente", "15sp", (1, 1, 1, 0.92)),
                              L(f"[b]{money(deuda)}[/b]", "30sp", (1, 1, 1, 1)),
                              L(esc(sub), "13sp", (1, 1, 1, 0.9)),
                              btn("Cómo pagar", lambda: self._pagar(d.pendientes, deuda), bg=(1, 1, 1, 1), color=RED,
                                  h=46),
                              btn("Ver facturas", lambda: self.set_tab("facturas"), bg=(0.6, 0.15, 0.15, 1), h=42),
                              bg=RED))
        else:
            b.add_widget(card(L("[b]No tienes deuda[/b]", "22sp", (1, 1, 1, 1), halign="center"),
                              L("Estás al día en tus pagos. ¡Gracias!", "15sp", (1, 1, 1, 0.95), halign="center"),
                              bg=GREEN))
        stats = consumo_stats(d.consumo)
        act = stats["actual"]
        if act:
            tot = float(act.get("descargaGB") or 0) + float(act.get("subidaGB") or 0)
            cons = card(L("Consumo este mes", "13sp", MUTED), L(f"[b]{gb(tot)}[/b]", "19sp", DARK),
                        L(f"Bajada {gb(act.get('descargaGB'))} · Subida {gb(act.get('subidaGB'))}", "12sp", MUTED))
            tappable(cons, lambda: self.set_tab("consumo"))
            b.add_widget(cons)
        m = d.mensaje
        if m and (m.get("titulo") or m.get("texto")):
            b.add_widget(card(Factory.Section(text=esc(m.get("titulo") or "Mensaje de tu proveedor")),
                              L(esc(m.get("texto") or ""), "14sp", TEXT),
                              L(fecha(str(m.get("fecha") or "")[:10]), "12sp", MUTED)))
        plan = c.get("plan") or {}
        b.add_widget(card(Factory.Section(text="Mi plan"), kv_rows([
            ("Plan", esc(plan.get("nombre") or "—")), ("Velocidad", esc(plan.get("velocidad") or "—")),
            ("Mensualidad", money(plan.get("precio") or 0)),
            ("Vence cada mes", f"Día {esc(c.get('diaVencimiento') or '—')}"),
            ("Titular", esc(c.get("nombre") or "—")), ("Dirección", esc(c.get("direccion") or "—"))])))
        u = d.recibos[0] if d.recibos else None
        last = card(Factory.Section(text="Último pago"))
        if u:
            last.add_widget(ListRow(u.get("periodo", ""), f"Pagado el {fecha(u.get('fechaPago'))} · {u.get('metodo', '')}",
                                    "", MUTED, money(u.get("monto")), GREEN, lambda: self._recibo(u)))
            last.add_widget(btn("Ver todos los recibos", lambda: self.set_tab("recibos"), bg=SOFT, color=DARK, h=42))
        else:
            last.add_widget(L("Aún no hay pagos registrados.", "14sp", MUTED))
        b.add_widget(last)

    def _deuda(self) -> float:
        """La deuda que informa RedPanel; si no la informa, la suma de los pendientes."""
        return round(self.d.deuda, 2) if self.d.deuda is not None else total_deuda(self.d.pendientes)

    def _mini(self, label, value, sub, color, cb):
        c = card(L(label, "13sp", MUTED), L(f"[b]{esc(value)}[/b]", "19sp", color), L(esc(sub), "11sp", MUTED))
        c.size_hint_y = 1
        tappable(c, cb)
        return c

    # --- pestaña Pendientes ---------------------------------------------------------
    def _tab_facturas(self, b):
        d = self.d
        deuda = self._deuda()
        if deuda > 0:
            b.add_widget(card(L("Total a pagar", "14sp", (1, 1, 1, 0.9)), L(f"[b]{money(deuda)}[/b]", "26sp",
                                                                              (1, 1, 1, 1)),
                              btn("Cómo pagar", lambda: self._pagar(d.pendientes, deuda), bg=(1, 1, 1, 1),
                                  color=RED, h=46), bg=RED))
        else:
            b.add_widget(card(L("[b]¡Estás al día![/b]", "20sp", (1, 1, 1, 1)),
                              L("No tienes facturas pendientes.", "14sp", (1, 1, 1, 0.92)), bg=GREEN))
        hoy = date.today()
        for f in d.pendientes:
            tag, color = estado_factura(f, hoy)
            b.add_widget(ListRow(f.get("periodo", ""), f"{f.get('numero', '')} · Emitida {fecha(f.get('emision'))}",
                                 tag, TAG[color], money(f.get("monto")), TEXT, lambda f=f: self._factura(f)))

    def _factura(self, f):
        tag, color = estado_factura(f)
        rows = [("Concepto", esc(f.get("concepto") or "Servicio de internet")), ("Periodo", esc(f.get("periodo"))),
                ("Emisión", fecha(f.get("emision"))), ("Vencimiento", fecha(f.get("vencimiento")))]
        if f.get("corte"):
            rows.append(("Corte del servicio", fecha(f.get("corte"))))
        rows += [("Estado", "Vencida" if f.get("estado") == "vencida" else "Pendiente"), ("Monto", money(f.get("monto")))]
        self._sheet(f"Factura {f.get('numero', '')}", [kv_rows(rows)],
                    [("Cómo pagar", lambda: self._pagar([f], float(f.get("monto") or 0)), GREEN, (1, 1, 1, 1))])

    def _pagar(self, facturas, total):
        c = self.d.cliente
        items = [L(f"Paga [b]{money(total)}[/b] por cualquiera de estos medios:", "15sp")]
        for m in self.empresa.formas_pago:
            items.append(L(f"•  {esc(m)}", "14sp", TEXT))
        items.append(L(f"Indica tu código de cliente [b]{esc(c.get('codigo'))}[/b] y envíanos la foto del comprobante.",
                       "13sp", MUTED))
        acts = []
        if self.empresa.whatsapp:
            acts.append(("Enviar comprobante por WhatsApp",
                         lambda: self._wa(mensaje_pago(c, facturas, total)), (0.15, 0.68, 0.38, 1), (1, 1, 1, 1)))
        self._sheet(f"Pagar {money(total)}", items, acts)

    def _wa(self, texto):
        if not self.empresa.whatsapp:
            self.toast("El número de WhatsApp de la empresa aún no está configurado.", error=True)
            return
        App.get_running_app().open_url(wa_link(self.empresa.whatsapp, texto))

    # --- pestaña Pagados ------------------------------------------------------------
    def _tab_recibos(self, b):
        d = self.d
        anios = sorted({str(r.get("fechaPago", ""))[:4] for r in d.recibos if r.get("fechaPago")}, reverse=True)
        sp = Factory.Spinner(text=self.recibo_anio or "Todos los años", values=["Todos los años"] + anios,
                             size_hint_y=None, height=dp(44))

        def pick(_, v):
            self.recibo_anio = "" if v == "Todos los años" else v
            self.set_tab("recibos")

        sp.bind(text=pick)
        lista = [r for r in d.recibos if not self.recibo_anio or str(r.get("fechaPago", "")).startswith(self.recibo_anio)]
        total = sum(float(r.get("monto") or 0) for r in lista)
        b.add_widget(sp)
        b.add_widget(L(f"{len(lista)} recibo(s) · {money(total)}", "13sp", MUTED))
        for r in lista:
            b.add_widget(ListRow(r.get("periodo", ""), f"{r.get('numero', '')} · {fecha(r.get('fechaPago'))}",
                                 f"Pagado · {r.get('metodo', '')}", GREEN, money(r.get("monto")), GREEN,
                                 lambda r=r: self._recibo(r)))
        if not lista:
            b.add_widget(L("No hay recibos.", "14sp", MUTED, halign="center", h=dp(60)))

    def _recibo(self, r):
        c = self.d.cliente
        rows = [("N° recibo", esc(r.get("numero"))), ("Factura", esc(r.get("factura") or "—")),
                ("Cliente", esc(c.get("nombre"))), ("Código", esc(c.get("codigo"))), ("Periodo", esc(r.get("periodo"))),
                ("Fecha de pago", fecha(r.get("fechaPago"))), ("Medio", esc(r.get("metodo"))),
                ("N° operación", esc(r.get("operacion") or "—")), ("Monto", money(r.get("monto")))]

        def share():
            try:
                diagnose.share_text(texto_recibo(self.empresa.nombre, c, r), f"Recibo {r.get('numero', '')}")
            except Exception:                                  # noqa: BLE001
                self.toast("No se pudo compartir el recibo.", error=True)

        self._sheet(f"{self.empresa.nombre} · Recibo de pago",
                    [L("[b]PAGADO[/b]", "15sp", GREEN), kv_rows(rows)],
                    [("Compartir recibo", share, GREEN, (1, 1, 1, 1))])

    # --- pestaña Consumo ------------------------------------------------------------
    def _tab_consumo(self, b):
        data = self.d.consumo
        if not data:
            b.add_widget(card(L("Sin datos de consumo.", "15sp", MUTED, halign="center")))
            return
        ch = ConsumoChart()
        ch.data = data
        b.add_widget(card(Factory.Section(text="Últimos 12 meses (GB)"),
                          L("[b][color=2e9e4f]Descarga[/color][/b]  (barra oscura)     [b][color=8dc63f]Subida[/color][/b]  (barra clara)", "12sp", MUTED), ch))
        s = consumo_stats(data)
        b.add_widget(card(kv_rows([("Promedio mensual", gb(s["promedio"])),
                                   ("Mes de mayor uso", f"{esc(s['pico'].get('etiqueta', ''))} · {gb(s['pico_total'])}"),
                                   ("Total 12 meses", gb(s["anual"]))])))
        rows = []
        for d in reversed(data):
            tot = float(d.get("descargaGB") or 0) + float(d.get("subidaGB") or 0)
            mes = f"{d.get('etiqueta', '')} {str(d.get('mes', ''))[:4]}" + (" (en curso)" if d.get("parcial") else "")
            rows.append((mes, f"{gb(d.get('descargaGB'))} / {gb(d.get('subidaGB'))} · {gb(tot)}"))
        b.add_widget(card(Factory.Section(text="Detalle mensual"), L("Descarga / Subida · Total", "12sp", MUTED),
                          kv_rows(rows)))

    # --- ventana de detalle ---------------------------------------------------------
    def _sheet(self, title, items, actions):
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8), padding=dp(6))
        box.bind(minimum_height=box.setter("height"))
        for it in items:
            box.add_widget(it)
        pop = Popup(title=title, size_hint=(0.92, None))
        for text, cb, bg, color in actions:
            box.add_widget(btn(text, lambda cb=cb: (pop.dismiss(), cb()), bg=bg, color=color))
        box.add_widget(btn("Cerrar", pop.dismiss, bg=SOFT, color=DARK, h=44))
        pop.content = box
        box.bind(height=lambda *_: setattr(pop, "height", min(box.height + dp(90), dp(640))))
        pop.height = min(box.height + dp(90), dp(640))
        pop.open()

    def back(self) -> bool:
        """Botón atrás de Android: vuelve a la pestaña Inicio antes de salir del portal."""
        if self.logged and self.tab != "inicio":
            self.set_tab("inicio")
            return True
        return False


def load_kv():
    Builder.load_string(KV)
