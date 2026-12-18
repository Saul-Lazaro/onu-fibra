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
        cliente = r.get("cliente") or {}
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
            c = self._http("GET", "/cliente")
        except SessionExpired:
            return self.estado_guardado()
        except PortalError:
            return self.estado_guardado()
        if isinstance(c, dict) and c.get("estado"):
            self._guardar_estado(c.get("estado"), c.get("deuda"))
        return self.estado_guardado()

    def cargar(self) -> Datos:
        c = self._http("GET", "/cliente")
        if isinstance(c, dict) and c.get("estado"):
            self._guardar_estado(c.get("estado"), c.get("deuda"))
        p = self._http("GET", "/facturas/pendientes")
        r = self._http("GET", "/recibos")
        try:
            k = self._http("GET", "/consumo?meses=12")
        except SessionExpired:
            raise
        except PortalError:
            k = []                                    # el consumo es opcional
        return Datos(c if isinstance(c, dict) else {}, p or [], r or [], k or [])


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
