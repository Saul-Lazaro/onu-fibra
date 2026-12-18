"""Portal de clientes RedPanel contra una API simulada con el mismo contrato."""
import json
from datetime import date

import pytest

from fakes import Base, FakeServer
from onuchanger.portal import (Portal, PortalError, SessionExpired, consumo_stats, estado_factura, fecha, gb,
                               mensaje_pago, money, total_deuda, wa_link)


def api_state():
    return {"dni": "41234567", "cel": "987654321", "token": "tok-1", "logins": 0, "fails": 0,
            "cliente": {"codigo": "1001", "nombre": "Juan Pérez Huamán", "documento": "41234567",
                        "direccion": "Av. Los Próceres 1180", "estado": "activo", "ip": "10.20.1.45",
                        "diaVencimiento": 28, "plan": {"nombre": "Fibra Plus 400", "velocidad": "400 Mbps",
                                                       "precio": 109.9}},
            "pendientes": [{"id": "F1", "numero": "F001-1", "periodo": "Noviembre 2026", "emision": "2026-11-01",
                            "vencimiento": "2026-11-28", "monto": 109.9, "estado": "vencida", "corte": "2026-12-06"},
                           {"id": "F2", "numero": "F001-2", "periodo": "Diciembre 2026", "emision": "2026-12-01",
                            "vencimiento": "2026-12-28", "monto": "109.90", "estado": "pendiente"}],
            "recibos": [{"id": "R1", "numero": "R001-9", "periodo": "Octubre 2026", "fechaPago": "2026-10-12",
                         "monto": 109.9, "metodo": "Yape", "operacion": "123456"}],
            "consumo": [{"mes": "2026-11", "etiqueta": "Nov", "descargaGB": 480, "subidaGB": 60, "parcial": False},
                        {"mes": "2026-12", "etiqueta": "Dic", "descargaGB": 200, "subidaGB": 20, "parcial": True}]}


class ApiHandler(Base):
    def j(self, obj, status=200):
        return self.send(json.dumps(obj), status, ctype="application/json")

    def authed(self):
        return self.headers.get("Authorization") == "Bearer " + self.state["token"]

    def do_GET(self):
        st, p = self.state, self.path
        if p == "/api/v1/empresa":
            return self.j({"nombre": "Red Maxs Solution", "whatsapp": "+51 982 877 033", "telefono": "982877033",
                           "formasPago": ["Yape al 999 999 999", {"banco": "BCP", "numero": "191-000"}],
                           "logo": "data:image/png;base64,AAAA"})
        if not self.authed():
            return self.j({"message": "Unauthenticated."}, 401)
        routes = {"/api/v1/cliente": st["cliente"], "/api/v1/facturas/pendientes": st["pendientes"],
                  "/api/v1/recibos": st["recibos"], "/api/v1/consumo?meses=12": st["consumo"]}
        if p in routes:
            return self.j(routes[p])
        return self.j({"message": "no"}, 404)

    def do_POST(self):
        st = self.state
        data = json.loads(self.body() or "{}")
        if self.path == "/api/v1/auth/login":
            if st["fails"] >= 5:
                return self.j({"message": "Too Many Attempts."}, 429)
            if data.get("usuario") == st["dni"] and data.get("clave").replace(" ", "") == st["cel"]:
                st["logins"] += 1
                return self.j({"token": st["token"], "cliente": st["cliente"]})
            st["fails"] += 1
            return self.j({"mensaje": "El DNI o el celular no coinciden."}, 422)
        if self.path == "/api/v1/auth/logout":
            st["logged_out"] = self.authed()
            return self.j({"ok": True})
        return self.j({"message": "no"}, 404)


@pytest.fixture
def api():
    with FakeServer(ApiHandler, api_state()) as srv:
        yield srv


def test_login_load_and_session_persists(api, tmp_path):
    p = Portal(str(tmp_path), base="http://" + api.host + "/api/v1")
    assert not p.hay_sesion()
    c = p.login("41234567", "987 654 321")
    assert c["nombre"].startswith("Juan") and p.hay_sesion()
    d = p.cargar()
    assert d.cliente["codigo"] == "1001" and len(d.pendientes) == 2 and d.consumo[-1]["parcial"]
    p2 = Portal(str(tmp_path), base="http://" + api.host + "/api/v1")          # al abrir de nuevo la app
    assert p2.hay_sesion() and p2.usuario == "41234567" and p2.cargar().recibos
    p2.logout()
    assert api.state["logged_out"] and not Portal(str(tmp_path), base="http://" + api.host + "/api/v1").hay_sesion()


def test_wrong_credentials_and_rate_limit(api, tmp_path):
    p = Portal(str(tmp_path), base="http://" + api.host + "/api/v1")
    with pytest.raises(PortalError, match="no coinciden"):
        p.login("41234567", "000")
    api.state["fails"] = 5
    with pytest.raises(PortalError, match="Demasiados intentos"):
        p.login("41234567", "987654321")
    with pytest.raises(PortalError, match="DNI"):
        p.login("", "")


def test_expired_session(api, tmp_path):
    p = Portal(str(tmp_path), base="http://" + api.host + "/api/v1")
    p.login("41234567", "987654321")
    api.state["token"] = "otro"
    with pytest.raises(SessionExpired):
        p.cargar()
    assert not p.hay_sesion()


def test_no_connection(tmp_path):
    p = Portal(str(tmp_path), base="http://127.0.0.1:9/api/v1", timeout=2)
    with pytest.raises(PortalError, match="Sin conexión"):
        p.login("1", "2")


def test_empresa(api, tmp_path):
    e = Portal(str(tmp_path), base="http://" + api.host + "/api/v1").empresa()
    assert e.nombre == "Red Maxs Solution" and e.whatsapp == "51982877033"
    assert e.formas_pago == ["Yape al 999 999 999", "BCP · 191-000"]


def test_formats_and_helpers():
    st = api_state()
    assert money(1234.5) == "S/ 1,234.50" and money("109.90") == "S/ 109.90"
    assert fecha("2026-11-28") == "28/11/2026" and fecha(None) == "—"
    assert gb(480) == "480 GB" and gb(1500) == "1.5 TB"
    assert total_deuda(st["pendientes"]) == 219.8
    hoy = date(2026, 12, 26)
    assert estado_factura(st["pendientes"][0], hoy) == ("Vencida el 28/11/2026 · corte 06/12/2026", "red")
    assert estado_factura(st["pendientes"][1], hoy) == ("Vence en 2 día(s)", "amber")
    s = consumo_stats(st["consumo"])
    assert s["promedio"] == 540 and s["pico"]["etiqueta"] == "Nov" and s["anual"] == 760
    msg = mensaje_pago(st["cliente"], st["pendientes"], 219.8)
    assert "S/ 219.80" in msg and "Noviembre 2026, Diciembre 2026" in msg
    assert wa_link("51982877033", "Hola, soy") == "https://wa.me/51982877033?text=Hola%2C%20soy"


def test_service_status_is_remembered_offline(api, tmp_path):
    from onuchanger.portal import es_cortado
    assert es_cortado("suspendido") and es_cortado("CORTADO") and not es_cortado("activo") and not es_cortado(None)
    base = "http://" + api.host + "/api/v1"
    p = Portal(str(tmp_path), base=base)
    assert p.consultar_estado() == ""                         # sin sesión ni estado previo
    p.login("41234567", "987654321")
    api.state["cliente"]["estado"] = "suspendido"
    assert p.consultar_estado() == "cortado"
    # Sin internet (cliente cortado): se usa el último estado guardado
    off = Portal(str(tmp_path), base="http://127.0.0.1:9/api/v1", timeout=1)
    assert off.estado_guardado() == "cortado" and off.consultar_estado() == "cortado"
    # Cerrar sesión no borra el estado (no sirve para saltarse el bloqueo)
    p.logout()
    assert Portal(str(tmp_path), base=base).estado_guardado() == "cortado"
    # Al pagar y volver a ingresar, se habilita
    api.state["cliente"]["estado"] = "activo"
    p.login("41234567", "987654321")
    p.cargar()
    assert Portal(str(tmp_path), base=base).estado_guardado() == "activo"
