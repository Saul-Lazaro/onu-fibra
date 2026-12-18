"""Portal de clientes RedPanel contra una API simulada con el mismo contrato."""
import json
from datetime import date

import pytest

from fakes import Base, FakeServer
from onuchanger.portal import (Portal, PortalError, SessionExpired, consumo_stats, estado_factura, fecha, gb,
                               mensaje_pago, money, total_deuda, wa_link)


def api_state():
    """Como la API real de RedPanel (dic. 2026): {cliente:{...}}, {recibos:[...]}, {meses:[...]}."""
    return {"dni": "41234567", "cel": "987654321", "token": "tok-1", "logins": 0, "fails": 0,
            "cliente": {"codigo": "CLI-00001", "nombre": "Juan Pérez Huamán", "documento": "41234567",
                        "direccion": None, "estado": "activo", "ip": "10.20.1.45", "dia_pago": 28,
                        "deuda": 219.8, "facturacion": "pospago", "fecha_corte": None, "motivo_corte": None,
                        "meses_pendientes": [], "cuentas": [], "servicios": [], "mensajes_sin_leer": 1,
                        "ultimo_mensaje": {"id": 1, "titulo": "Mantenimiento", "texto": "El sábado habrá mantenimiento.",
                                           "fecha": "2026-12-10T10:00:00-05:00"},
                        "plan": {"nombre": "Fibra Plus 400", "bajada": 400, "subida": 400, "precio": 109.9,
                                 "precio_internet": 109.9, "servicios": []}},
            "recibos": [{"numero": "R-00009", "periodo": "2026-10", "estado": "pagado", "fecha_emision": "2026-10-01",
                         "vence": "2026-10-28", "fecha_corte": "2026-11-06", "fecha_pago": "2026-10-12",
                         "monto": 109.9, "pagado": 109.9, "metodo": "yape", "metodo_pago": "Yape",
                         "operacion": "123456", "concepto": "Servicio de internet"},
                        {"numero": "R-00010", "periodo": "2026-11", "estado": "pendiente", "fecha_emision": "2026-11-01",
                         "vence": "2026-11-28", "fecha_corte": "2026-12-06", "fecha_pago": None, "monto": 109.9,
                         "pagado": 0, "saldo_pendiente": 109.9, "concepto": "Servicio de internet Noviembre"},
                        {"numero": "R-00011", "periodo": "2026-12", "estado": "pendiente", "fecha_emision": "2026-12-01",
                         "vence": "2099-12-28", "fecha_corte": None, "fecha_pago": None, "monto": "109.90",
                         "pagado": 0, "saldo_pendiente": None, "concepto": "Servicio de internet Diciembre"}],
            "consumo": [{"mes": "2026-11", "bajada_bytes": 480e9, "subida_bytes": 60e9},
                        {"mes": date.today().strftime("%Y-%m"), "bajada_bytes": 200e9, "subida_bytes": 20e9}]}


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
        if p == "/api/v1/facturas/pendientes":     # ruta antigua: no reconoce la sesión nueva
            return self.j({"mensaje": "Su sesión expiró. Ingrese nuevamente."}, 401)
        if not self.authed():
            return self.j({"mensaje": "Tu sesión expiró. Ingresa nuevamente."}, 401)
        routes = {"/api/v1/cliente": {"cliente": st["cliente"]}, "/api/v1/recibos": {"recibos": st["recibos"]},
                  "/api/v1/consumo?meses=12": {"meses": st["consumo"]}}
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
            return self.j({"mensaje": "DNI o celular incorrectos. Usa los datos registrados en tu contrato."}, 401)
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
    assert d.cliente["codigo"] == "CLI-00001" and d.deuda == 219.8 and d.consumo[-1]["parcial"]
    assert [f["periodo"] for f in d.pendientes] == ["Noviembre 2026", "Diciembre 2026"]
    assert d.pendientes[0]["estado"] == "vencida" and d.pendientes[1]["estado"] == "pendiente"
    assert d.pendientes[0]["monto"] == 109.9 and d.pendientes[1]["monto"] == 109.9
    assert [r["periodo"] for r in d.recibos] == ["Octubre 2026"] and d.recibos[0]["metodo"] == "Yape"
    assert d.cliente["plan"]["velocidad"] == "400 Mbps" and d.cliente["diaVencimiento"] == 28
    assert d.consumo[0] == {"mes": "2026-11", "etiqueta": "Nov", "descargaGB": 480.0, "subidaGB": 60.0,
                            "parcial": False}
    assert d.mensaje["titulo"] == "Mantenimiento"
    p2 = Portal(str(tmp_path), base="http://" + api.host + "/api/v1")          # al abrir de nuevo la app
    assert p2.hay_sesion() and p2.usuario == "41234567" and p2.cargar().recibos
    p2.logout()
    assert api.state["logged_out"] and not Portal(str(tmp_path), base="http://" + api.host + "/api/v1").hay_sesion()


def test_wrong_credentials_and_rate_limit(api, tmp_path):
    p = Portal(str(tmp_path), base="http://" + api.host + "/api/v1")
    with pytest.raises(PortalError, match="incorrectos"):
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
    st = {"pendientes": [{"id": "F1", "numero": "F001-1", "periodo": "Noviembre 2026", "emision": "2026-11-01",
                          "vencimiento": "2026-11-28", "monto": 109.9, "estado": "vencida", "corte": "2026-12-06"},
                         {"id": "F2", "numero": "F001-2", "periodo": "Diciembre 2026", "emision": "2026-12-01",
                          "vencimiento": "2026-12-28", "monto": "109.90", "estado": "pendiente"}],
          "cliente": {"codigo": "1001", "nombre": "Juan"},
          "consumo": [{"mes": "2026-11", "etiqueta": "Nov", "descargaGB": 480, "subidaGB": 60, "parcial": False},
                      {"mes": "2026-12", "etiqueta": "Dic", "descargaGB": 200, "subidaGB": 20, "parcial": True}]}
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


def test_meses_pendientes_and_old_format():
    from onuchanger.portal import a_pendiente, normalizar_cliente, normalizar_consumo
    f = a_pendiente("2026-10", hoy=date(2026, 12, 18))
    assert f["periodo"] == "Octubre 2026" and f["monto"] == 0.0
    f = a_pendiente({"periodo": "2026-11", "monto": 50, "vence": "2026-11-28"}, hoy=date(2026, 12, 18))
    assert f["estado"] == "vencida" and f["monto"] == 50.0
    # formato antiguo (README de la app de clientes) sigue funcionando
    old = {"codigo": "1", "plan": {"nombre": "P", "velocidad": "200 Mbps", "precio": 1}, "diaVencimiento": 5}
    assert normalizar_cliente(old)["plan"]["velocidad"] == "200 Mbps" and normalizar_cliente(old)["diaVencimiento"] == 5
    assert normalizar_consumo([{"mes": "2026-11", "etiqueta": "Nov", "descargaGB": 1, "subidaGB": 1}])[0]["descargaGB"] == 1
