"""Portal de clientes RedPanel (antes app aparte «Red Panel Clientes», Capacitor).

Misma API de RedPanel ISP, ahora por HTTPS:

  GET  /api/v1/empresa              {nombre, telefono, whatsapp, formasPago[], ...}  (pública)
  POST /api/v1/auth/login           {usuario: DNI/RUC, clave: celular} -> {token, cliente}
                                    422 datos incorrectos · 429 demasiados intentos
  POST /api/v1/auth/logout
  GET  /api/v1/cliente              {codigo, nombre, documento, direccion, plan{nombre,velocidad,precio},
                                     estado, motivoCorte, fechaCorte, ip, diaVencimiento, deuda}
  GET  /api/v1/facturas/pendientes  [{id, numero, periodo, concepto, emision, vencimiento, corte, monto, estado}]
  GET  /api/v1/recibos              [{id, numero, periodo, fechaPago, monto, metodo, operacion}]
  GET  /api/v1/consumo?meses=12     [{mes, etiqueta, descargaGB, subidaGB, parcial}]

Todas menos /empresa y /auth/login piden `Authorization: Bearer <token>` (401 = sesión vencida).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import quote

import requests

API_BASE = "https://redmax.maxsolution.pe/api/v1"
MONEDA = "S/"


class PortalError(Exception):
    pass


class SessionExpired(PortalError):
    pass


@dataclass
class Empresa:
    nombre: str = "Red Maxs Solution"
    whatsapp: str = ""
    telefono: str = ""
    formas_pago: list[str] = field(default_factory=lambda: ["Pago en oficina"])


@dataclass
class Datos:
    cliente: dict
    pendientes: list[dict]
    recibos: list[dict]
    consumo: list[dict]
    deuda: float | None = None          # la que informa RedPanel (si no, suma de pendientes)
    mensaje: dict | None = None         # último mensaje del proveedor {titulo, texto, fecha}


MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
         "Noviembre", "Diciembre"]


def nombre_periodo(p) -> str:
    """'2026-11' -> 'Noviembre 2026' (si ya viene como texto, se deja igual)."""
    s = str(p or "")
    if len(s) >= 7 and s[4] == "-" and s[:4].isdigit() and s[5:7].isdigit() and 1 <= int(s[5:7]) <= 12:
        return f"{MESES[int(s[5:7]) - 1]} {s[:4]}"
    return s


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _pick(d: dict, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


# --- API nueva de RedPanel (dic. 2026) -> formato que usan las pantallas -----------
def normalizar_cliente(c: dict) -> dict:
    c = c.get("cliente", c) if isinstance(c, dict) else {}
    plan = dict(c.get("plan") or {})
    if "velocidad" not in plan and (plan.get("bajada") or plan.get("subida")):
        b, sb = plan.get("bajada"), plan.get("subida")
        plan["velocidad"] = f"{b:g} Mbps" if b == sb or not sb else f"{b:g} / {sb:g} Mbps"
    out = dict(c)
    out.update({
        "plan": plan,
        "motivoCorte": _pick(c, "motivoCorte", "motivo_corte"),
        "fechaCorte": _pick(c, "fechaCorte", "fecha_corte"),
        "diaVencimiento": _pick(c, "diaVencimiento", "dia_pago"),
    })
    return out


def normalizar_recibo(r: dict) -> dict:
    out = dict(r)
    out.update({
        "id": _pick(r, "id", "numero", default=""),
        "periodo": nombre_periodo(_pick(r, "periodo", default="")),
        "fechaPago": _pick(r, "fechaPago", "fecha_pago"),
        "emision": _pick(r, "emision", "fecha_emision"),
        "vencimiento": _pick(r, "vencimiento", "vence"),
        "corte": _pick(r, "corte", "fecha_corte"),
        "metodo": _pick(r, "metodo_pago", "metodo", default=""),
        "monto": _num(_pick(r, "pagado", "monto")) if _pick(r, "fechaPago", "fecha_pago") else _num(r.get("monto")),
    })
    return out


def es_pagado(r: dict) -> bool:
    est = str(r.get("estado") or "").lower()
    if est:
        return est.startswith("pagad")
    return bool(_pick(r, "fechaPago", "fecha_pago"))


def a_pendiente(r: dict, hoy: date | None = None) -> dict:
    """Recibo no pagado (o mes pendiente) -> factura pendiente para la pestaña Pendientes."""
    if not isinstance(r, dict):                   # meses_pendientes puede venir como '2026-11'
        r = {"periodo": r}
    f = normalizar_recibo(r)
    saldo = _pick(r, "saldo_pendiente", "saldo", "deuda")
    f["monto"] = _num(saldo) if saldo is not None else _num(r.get("monto"))
    f["concepto"] = r.get("concepto") or "Servicio de internet"
    venc = f.get("vencimiento")
    est = str(r.get("estado") or "").lower()
    vencida = est.startswith("vencid") or (dias_hasta(venc, hoy) is not None and dias_hasta(venc, hoy) < 0)
    f["estado"] = "vencida" if vencida else "pendiente"
    return f


def normalizar_consumo(k, hoy: date | None = None) -> list[dict]:
    meses = k.get("meses", []) if isinstance(k, dict) else (k or [])
    actual = (hoy or date.today()).strftime("%Y-%m")
    out = []
    for m in meses:
        if not isinstance(m, dict):
            continue
        if "descargaGB" in m:                     # formato antiguo
            out.append(m)
            continue
        mes = str(m.get("mes", ""))[:7]
        out.append({"mes": mes, "etiqueta": nombre_periodo(mes)[:3],
                    "descargaGB": round(_num(m.get("bajada_bytes")) / 1e9, 1),
                    "subidaGB": round(_num(m.get("subida_bytes")) / 1e9, 1),
                    "parcial": mes == actual})
    return sorted(out, key=lambda d: d.get("mes", ""))


def _texto_forma(f) -> str:
    """formasPago puede venir como texto o como objeto {nombre, numero, titular…}."""
    if isinstance(f, str):
        return f.strip()
    if isinstance(f, dict):
        partes = [str(f.get(k, "")).strip() for k in ("nombre", "tipo", "banco", "numero", "cuenta", "cci",
                                                      "titular", "detalle", "descripcion")]
        return " · ".join(p for p in partes if p)
    return str(f)


class Portal:
    def __init__(self, data_dir: str, base: str = API_BASE, session=None, timeout: float = 15.0):
        self.base = base.rstrip("/")
        self.file = os.path.join(data_dir, "portal_sesion.json")
        self.s = session or requests.Session()
        self.timeout = timeout
        self._saved = self._load()

    # --- sesión guardada en el celular ---------------------------------------
    def _load(self) -> dict:
        try:
            with open(self.file, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(self.file, "w", encoding="utf-8") as f:
                json.dump(self._saved, f)
        except OSError:
            pass

    @property
    def token(self) -> str:
        return self._saved.get("token", "")

    @property
    def usuario(self) -> str:
        return self._saved.get("usuario", "")

    def hay_sesion(self) -> bool:
        return bool(self.token)

    def _forget_token(self) -> None:
        self._saved.pop("token", None)
        self._save()

    # --- HTTP -------------------------------------------------------------------
    def _http(self, method: str, path: str, body=None, auth: bool = True):
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if auth and self.token:
            headers["Authorization"] = "Bearer " + self.token
        try:
            r = self.s.request(method, self.base + path, json=body, headers=headers, timeout=self.timeout)
        except requests.RequestException:
            raise PortalError("Sin conexión con el servidor. Revisa tu internet.") from None
        if r.status_code == 401 and auth:
            self._forget_token()
            raise SessionExpired("Tu sesión expiró. Ingresa nuevamente.")
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 429:
            raise PortalError("Demasiados intentos. Espera un minuto y vuelve a intentar.")
        if not r.ok:
            msg = data.get("mensaje") or data.get("message") if isinstance(data, dict) else None
            if r.status_code == 422 and not msg:
                msg = "El DNI o el celular no coinciden con los registrados."
            raise PortalError(msg or f"Error del servidor ({r.status_code}).")
        return data

    # --- API --------------------------------------------------------------------
    def login(self, usuario: str, clave: str) -> dict:
        usuario, clave = usuario.strip(), clave.strip()
        if not usuario or not clave:
            raise PortalError("Ingresa tu DNI y tu número de celular.")
        r = self._http("POST", "/auth/login", {"usuario": usuario, "clave": clave}, auth=False)
        if not isinstance(r, dict) or not r.get("token"):
            raise PortalError("El servidor no devolvió una sesión válida.")
        estado = {k: self._saved[k] for k in ("estado", "deuda") if k in self._saved}
        self._saved = {"token": r["token"], "usuario": usuario, **estado}
        self._save()
        cliente = normalizar_cliente(r.get("cliente") or {})
        if cliente.get("estado"):
            self._guardar_estado(cliente.get("estado"), cliente.get("deuda"))
        return cliente

    def logout(self) -> None:
        if self.token:
            try:
                self._http("POST", "/auth/logout")
            except PortalError:
                pass
        self._forget_token()

    def empresa(self) -> Empresa:
        d = self._http("GET", "/empresa", auth=False)
        e = Empresa()
        if isinstance(d, dict):
            e.nombre = d.get("nombre") or e.nombre
            e.whatsapp = "".join(ch for ch in str(d.get("whatsapp") or "") if ch.isdigit())
            e.telefono = str(d.get("telefono") or "")
            formas = [t for t in (_texto_forma(f) for f in (d.get("formasPago") or [])) if t]
            if formas:
                e.formas_pago = formas
        return e

    # --- estado del servicio guardado en el celular ---------------------------
    # Un cliente CORTADO suele no tener internet: se recuerda el último estado conocido
    # para poder bloquear «Mi Wi‑Fi» aunque no se pueda consultar en ese momento.
    def _guardar_estado(self, estado, deuda=None) -> None:
        self._saved["estado"] = "cortado" if es_cortado(estado) else "activo"
        if deuda is not None:
            self._saved["deuda"] = deuda
        self._save()

    def estado_guardado(self) -> str:
        """'cortado', 'activo' o '' si nunca se consultó."""
        return self._saved.get("estado", "")

    def consultar_estado(self) -> str:
        """Consulta el estado actual; sin conexión devuelve el último guardado."""
        if not self.hay_sesion():
            return self.estado_guardado()
        try:
            c = normalizar_cliente(self._http("GET", "/cliente"))
        except SessionExpired:
            return self.estado_guardado()
        except PortalError:
            return self.estado_guardado()
        if isinstance(c, dict) and c.get("estado"):
            self._guardar_estado(c.get("estado"), c.get("deuda"))
        return self.estado_guardado()

    def cargar(self) -> Datos:
        c = normalizar_cliente(self._http("GET", "/cliente"))
        if c.get("estado"):
            self._guardar_estado(c.get("estado"), c.get("deuda"))
        rec = self._http("GET", "/recibos")
        rec = rec.get("recibos", []) if isinstance(rec, dict) else (rec or [])
        pagados = [normalizar_recibo(r) for r in rec if isinstance(r, dict) and es_pagado(r)]
        pagados.sort(key=lambda r: str(r.get("fechaPago") or ""), reverse=True)
        pendientes = [a_pendiente(r) for r in rec if isinstance(r, dict) and not es_pagado(r)
                      and not str(r.get("estado") or "").lower().startswith("anulad")]
        vistos = {f.get("periodo") for f in pendientes}
        for m in c.get("meses_pendientes") or []:
            f = a_pendiente(m)
            if f.get("periodo") not in vistos:
                pendientes.append(f)
        try:
            k = normalizar_consumo(self._http("GET", "/consumo?meses=12"))
        except SessionExpired:
            raise
        except PortalError:
            k = []                                    # el consumo es opcional
        deuda = c.get("deuda")
        msg = c.get("ultimo_mensaje") if isinstance(c.get("ultimo_mensaje"), dict) else None
        return Datos(c, pendientes, pagados, k, _num(deuda) if deuda is not None else None, msg)



def es_cortado(estado) -> bool:
    """RedPanel: activo -> ACTIVO; suspendido / cortado -> CORTADO."""
    return str(estado or "").strip().lower() in ("cortado", "suspendido", "suspended", "cut", "inactivo")


# --- formatos (iguales a la app original) --------------------------------------
def money(n) -> str:
    try:
        v = float(n)
    except (TypeError, ValueError):
        v = 0.0
    return f"{MONEDA} {v:,.2f}"


def fecha(s) -> str:
    if not s:
        return "—"
    try:
        y, m, d = str(s)[:10].split("-")
        return f"{d}/{m}/{y}"
    except ValueError:
        return str(s)


def gb(n) -> str:
    try:
        v = float(n)
    except (TypeError, ValueError):
        return "—"
    if v >= 1000:
        return f"{v / 1000:.2f}".rstrip("0").rstrip(".") + " TB"
    return f"{v:.0f} GB" if v == int(v) else f"{v:.1f} GB"


def dias_hasta(s, hoy: date | None = None) -> int | None:
    try:
        d = datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (d - (hoy or date.today())).days


def total_deuda(pendientes: list[dict]) -> float:
    return round(sum(float(f.get("monto") or 0) for f in pendientes), 2)


def estado_factura(f: dict, hoy: date | None = None) -> tuple[str, str]:
    """(texto, color) de la etiqueta de una factura pendiente: red / amber / gray."""
    if f.get("estado") == "vencida":
        txt = "Vencida el " + fecha(f.get("vencimiento"))
        if f.get("corte"):
            txt += " · corte " + fecha(f.get("corte"))
        return txt, "red"
    d = dias_hasta(f.get("vencimiento"), hoy)
    if d is not None and d <= 3:
        return ("Vence hoy" if d <= 0 else f"Vence en {d} día(s)"), "amber"
    return "Vence " + fecha(f.get("vencimiento")), "gray"


def consumo_stats(consumo: list[dict]) -> dict:
    tot = lambda d: float(d.get("descargaGB") or 0) + float(d.get("subidaGB") or 0)
    completos = [d for d in consumo if not d.get("parcial")]
    prom = round(sum(tot(d) for d in completos) / len(completos)) if completos else 0
    pico = max(completos or consumo, key=tot) if consumo else None
    return {"promedio": prom, "pico": pico, "pico_total": tot(pico) if pico else 0,
            "anual": sum(tot(d) for d in consumo), "actual": consumo[-1] if consumo else None}


def wa_link(numero: str, texto: str) -> str:
    return f"https://wa.me/{numero}?text={quote(texto)}"


def mensaje_pago(cliente: dict, facturas: list[dict], total: float) -> str:
    return (f"Hola, soy {cliente.get('nombre', '')} (código {cliente.get('codigo', '')}). "
            f"Realicé el pago de {money(total)} por: " + ", ".join(str(f.get("periodo", "")) for f in facturas)
            + ". Adjunto comprobante.")


def texto_recibo(empresa: str, cliente: dict, r: dict) -> str:
    return (f"{empresa} - Recibo {r.get('numero', '')}\nCliente: {cliente.get('nombre', '')} "
            f"({cliente.get('codigo', '')})\nPeriodo: {r.get('periodo', '')}\nPagado: {fecha(r.get('fechaPago'))}"
            f" - {r.get('metodo', '')}\nMonto: {money(r.get('monto'))}")
