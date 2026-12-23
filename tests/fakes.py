"""ONUs simuladas para las pruebas: servidores HTTP reales que validan lo mismo
que los equipos (tokens, orden de campos, firma Check, cifrado de la clave)."""
from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, unquote, urlparse, urlsplit


def hexesc(s: str) -> str:
    return "".join(c if c.isalnum() or c == " " else f"\\x{ord(c):02x}" for c in s)


class FakeServer:
    """Arranca `handler_cls` en un puerto libre; `state` es compartido."""

    def __init__(self, handler_cls, state):
        handler = type("H", (handler_cls,), {"state": state})
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.state = state
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self.httpd.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


class Base(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    state: dict

    def log_message(self, *a):
        pass

    def body(self) -> str:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n).decode() if n else ""

    def send(self, text: str, status=200, ctype="text/html", cookies=None):
        data = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (cookies or {}).items():
            self.send_header("Set-Cookie", f"{k}={v}; path=/")
        self.end_headers()
        self.wfile.write(data)

    def cookie(self, name):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c[name].value if name in c else None


# =========================================================================
# Huawei
# =========================================================================

HUAWEI_LOGIN_PAGE = """<html><script src="/resource/common/safelogin.js"></script>
<script>function GetRandCount(){ $.post('/asp/GetRandCount.asp') }</script>
<input id="txt_Username"><input id="txt_Password" type="password"></html>"""


def huawei_state():
    return {
        "user": "Epuser", "password": "clave123",
        "wlans": {1: {"ssid": "Casa-2G", "enable": "1", "psk": "viejaclave1"},
                  5: {"ssid": "Casa-5G", "enable": "1", "psk": "viejaclave1"}},
        "devices": [("192.168.100.10", "AA:BB:CC:00:00:01", "SSID1", "Online", "celular-ana"),
                    ("192.168.100.11", "AA:BB:CC:00:00:02", "SSID5", "Online", "tv-sala"),
                    ("192.168.100.12", "AA:BB:CC:00:00:03", "LAN1", "Offline", "pc-viejo")],
        "filter_enable": "0", "filter_mode": "0", "filter": [],  # [(ssidname, mac)]
        "token_seq": 0, "page_token": None, "login_token": None, "login_conn": None,
        "sid": None, "fail": 0, "log": [],
    }


class HuaweiHandler(Base):
    def authed(self):
        return self.state["sid"] and self.cookie("Cookie") == f"sid={self.state['sid']}"

    def new_token(self):
        self.state["token_seq"] += 1
        self.state["page_token"] = hashlib.md5(str(self.state["token_seq"]).encode()).hexdigest()
        return self.state["page_token"]

    def page(self, js):
        return f'<html><input type="hidden" name="onttoken" id="hwonttoken" value="{self.new_token()}">' \
               f"<script>{js}</script></html>"

    def do_GET(self):
        p = urlsplit(self.path)
        if p.path == "/":
            return self.send(HUAWEI_LOGIN_PAGE)
        if not self.authed():
            return self.send("<script>var pageName = '/'; top.location.replace(pageName);</script>")
        if p.path == "/index.asp":
            return self.send(self.page("var x=1;"))
        if p.path == "/html/amp/wlanbasic/WlanBasic.asp":
            rows = ",".join(
                f'new stWlan("{hexesc(f"InternetGatewayDevice.LANDevice.1.WLANConfiguration.{i}")}",'
                f'"{i}","{w["enable"]}","{hexesc(w["ssid"])}","1","11i")' for i, w in self.state["wlans"].items())
                # La página también trae las claves (como la real) -- no se usan para escribir.
            if self.state.get("psk_pos2"):
                psk = ",".join(f'new stPreSharedKey("{hexesc(f"InternetGatewayDevice.LANDevice.1.WLANConfiguration.{i}.PreSharedKey.1")}","","{hexesc(w["psk"])}")'
                               for i, w in self.state["wlans"].items())
            else:
                psk = ",".join(f'new stPreSharedKey("{hexesc(f"InternetGatewayDevice.LANDevice.1.WLANConfiguration.{i}.PreSharedKey.1")}","{hexesc(w["psk"])}","")'
                               for i, w in self.state["wlans"].items())
            return self.send(self.page(f"var WlanArr = new Array({rows},null); var wpaPskKey = new Array({psk},null);"))
        if p.path == "/html/bbsp/wlanmacfilter/wlanmacfilter.asp":
            rows = ",".join(
                f'new stMacFilter("InternetGatewayDevice.X_HW_Security.WLANMacFilter.{i + 1}","{s}","{hexesc(m)}")'
                for i, (s, m) in enumerate(self.state["filter"]))
            return self.send(self.page(f"var enableFilter = '{self.state['filter_enable']}'; "
                                       f"var Mode = '{self.state['filter_mode']}'; "
                                       f"var MacFilterSrc = new Array({rows}, null);"))
        return self.send("not found", 404)

    def do_POST(self):
        p = urlsplit(self.path)
        raw = self.body()
        form = parse_qsl(raw, keep_blank_values=True)
        st = self.state
        if p.path == "/asp/GetRandCount.asp":
            st["login_token"] = "%032x" % random.getrandbits(128)
            st["login_conn"] = id(self.connection)
            return self.send("﻿" + st["login_token"])
        if p.path == "/login.cgi":
            f = dict(form)
            ok = (f.get("UserName") == st["user"] and base64.b64decode(f.get("PassWord", "")).decode() == st["password"]
                  and f.get("x.X_HW_Token") == st["login_token"] and st["login_conn"] == id(self.connection))
            if not ok:
                st["fail"] += 1
                return self.send(HUAWEI_LOGIN_PAGE)
            st["sid"] = "%016x" % random.getrandbits(64)
            return self.send("<script>window.location='/index.asp';</script>", cookies={"Cookie": f"sid={st['sid']}"})
        if not self.authed():
            return self.send("<script>var pageName = '/'; top.location.replace(pageName);</script>")
        if p.path == "/logout.cgi":
            st["sid"] = None
            return self.send("ok")
        if p.path == "/html/bbsp/common/GetLanUserDevInfo.asp":
            rows = ",".join(f'new USERDevice("InternetGatewayDevice.LANDevice.1.X_HW_UserDev.{i}","{hexesc(ip)}",'
                            f'"{hexesc(mac)}","{port}","DHCP","","{status}","x","0:10","{name}","1","1","0")'
                            for i, (ip, mac, port, status, name) in enumerate(st["devices"], 1))
            return self.send(f"var UserDevinfo = new Array({rows},null);")

        # --- escrituras: RequestFile literal, token válido y al final -------------
        assert "%2F" not in p.query, "RequestFile debe ir con '/' literal"
        if not form or form[-1][0] != "x.X_HW_Token" or form[-1][1] != st["page_token"]:
            return self.send("<script>alert('token error')</script>")
        st["page_token"] = None  # un solo uso
        q = dict(parse_qsl(p.query))
        f = dict(form)
        st["log"].append((p.path, q, form))
        if p.path == "/html/amp/wlanbasic/set.cgi":
            inst = int(q["x"].rsplit(".", 1)[1])
            if "x.SSID" in f:
                st["wlans"][inst]["ssid"] = f["x.SSID"]
            if "k.PreSharedKey" in f:
                assert q["k"] == q["x"] + ".PreSharedKey.1"
                st["wlans"][inst]["psk"] = f["k.PreSharedKey"]
            return self.send("<script>top.location.replace('/html/amp/wlanbasic/WlanBasic.asp')</script>")
        if p.path == "/html/bbsp/wlanmacfilter/add.cgi":
            st["filter"].append((f["x.SSIDName"], f["x.SourceMACAddress"]))
            return self.send("ok")
        if p.path == "/html/bbsp/wlanmacfilter/del.cgi":
            names = [k for k, _ in form if k.startswith("InternetGatewayDevice.")]
            idx = {int(n.rsplit(".", 1)[1]) - 1 for n in names}
            st["filter"] = [e for i, e in enumerate(st["filter"]) if i not in idx]
            return self.send("ok")
        if p.path == "/html/bbsp/wlanmacfilter/set.cgi":
            st["filter_enable"], st["filter_mode"] = f["x.WlanMacFilterRight"], f["x.WlanMacFilterPolicy"]
            return self.send("ok")
        return self.send("not found", 404)


# =========================================================================
# ZTE
# =========================================================================

def zte_state():
    from Crypto.PublicKey import RSA
    key = RSA.generate(1024)
    return {
        "user": "user", "password": "Zte#1234", "rsa": key,
        "aps": {
            "DEV.WIFI.AP1": {"ESSID": "Hogar", "Enable": "1", "WLANViewName": "DEV.WIFI.RD1", "psk": "pass2g-old",
                             "BeaconType": "11i", "11iAuthMode": "PSKAuthentication", "11iEncryptType": "AESEncryption"},
            "DEV.WIFI.AP5": {"ESSID": "Hogar-5G", "Enable": "1", "WLANViewName": "DEV.WIFI.RD2", "psk": "pass5g-old",
                             "BeaconType": "11i", "11iAuthMode": "PSKAuthentication", "11iEncryptType": "AESEncryption"},
            "DEV.WIFI.AP2": {"ESSID": "", "Enable": "0", "WLANViewName": "DEV.WIFI.RD1", "psk": "",
                             "BeaconType": "None"},
        },
        "clients": [("AA:BB:CC:11:11:11", "192.168.1.20", "moto-g", "DEV.WIFI.AP1"),
                    ("AA:BB:CC:22:22:22", "192.168.1.21", "laptop", "DEV.WIFI.AP5")],
        "policy": {"DEV.WIFI.AP1": "Disabled", "DEV.WIFI.AP2": "Disabled", "DEV.WIFI.AP5": "Disabled"},
        "rules": [],  # dicts Name/Interface/MACAddress
        "sess": None, "challenge": None, "tmp": None, "logged": False, "log": [],
    }


def _para(k, v):
    return f"<ParaName>{k}</ParaName><ParaValue>{v}</ParaValue>"


class ZteHandler(Base):
    def xml(self, inner, err="SUCC"):
        return self.send(f"<ajax_response_xml_root><IF_ERRORSTR>{err}</IF_ERRORSTR>{inner}</ajax_response_xml_root>",
                         ctype="text/xml")

    def do_GET(self):
        st = self.state
        p = urlsplit(self.path)
        q = dict(parse_qsl(p.query))
        if q.get("_type") == "loginData" and q.get("_tag") == "login_entry":
            st["sess"] = "%08x" % random.getrandbits(32)
            return self.send(json.dumps({"sess_token": st["sess"], "lockingTime": 0}), ctype="application/json")
        if q.get("_type") == "loginData" and q.get("_tag") == "login_token":
            st["challenge"] = str(random.randint(10 ** 7, 10 ** 8))
            return self.send(f"<ajax_response_xml_root>{st['challenge']}</ajax_response_xml_root>", ctype="text/xml")
        if p.path == "/" and not q:
            if not st["logged"]:
                return self.send("<html><script>var url='/?_type=loginData&_tag=login_entry';</script></html>")
            pem = st["rsa"].publickey().export_key().decode().replace("\n", "\\n")
            return self.send(f'<html><script>var IntegCheck = true; function asyEncode(s){{ var pubKey = "{pem}";'
                             f" return rsa(s, pubKey); }}</script></html>")
        if not st["logged"]:
            return self.xml("", "SessionTimeout")
        if q.get("_type") == "menuView":
            st["tmp"] = "%016x" % random.getrandbits(64)
            st["view"] = q["_tag"]
            esc = "".join(f"\\x{ord(c):02x}" for c in st["tmp"])
            return self.send(f'<html><script>_sessionTmpToken = "{esc}";</script></html>')
        if q.get("_type") == "menuData":
            return self.menu_data(q["_tag"])
        return self.send("nf", 404)

    def menu_data(self, tag):
        st = self.state
        from onuchanger.drivers.zte import aes_encrypt
        if tag == "wlan_wlansssidconf_lua.lua":
            if st.get("view") != "wlanBasic":
                return self.xml("", "SessionTimeout")
            hide = ("psk", "11iAuthMode") if st.get("no_authmode") else ("psk",)   # firmware sin el campo de autenticación
            aps = "".join("<Instance>" + _para("_InstID", i) + "".join(_para(k, v) for k, v in a.items() if k not in hide)
                          + "</Instance>" for i, a in st["aps"].items())
            psks = "".join("<Instance>" + _para("_InstID", f"{i}.PSK1") +
                           _para("KeyPassphrase", aes_encrypt(a["psk"], st["tmp"], st["tmp"][::-1])) + "</Instance>"
                           for i, a in st["aps"].items())
            return self.xml(f"<OBJ_WLANAP_ID>{aps}</OBJ_WLANAP_ID><OBJ_WLANPSK_ID>{psks}</OBJ_WLANPSK_ID>"
                            "<encode>WEPKey</encode><encode>KeyPassphrase</encode>")
        if tag == "wlan_client_stat_lua.lua":
            rows = "".join("<Instance>" + _para("_InstID", f"DEV.WIFI.AD{i}") + _para("MACAddress", m.lower()) +
                           _para("IPAddress", ip) + _para("HostName", h) + _para("AliasName", ap) + "</Instance>"
                           for i, (m, ip, h, ap) in enumerate(st["clients"], 1))
            return self.xml(f"<OBJ_WLAN_AD_ID>{rows}</OBJ_WLAN_AD_ID>")
        if tag == "wlan_macfilteraclpolicy_lua.lua":
            rows = "".join("<Instance>" + _para("_InstID", i) + _para("ACLPolicy", v) + "</Instance>"
                           for i, v in st["policy"].items())
            return self.xml(f"<OBJ_WLANAP_ID>{rows}</OBJ_WLANAP_ID>")
        if tag == "wlan_macfilterrule_lua.lua":
            rows = "".join("<Instance>" + _para("_InstID", f"DEV.ACL{i}") + _para("Name", r["Name"]) +
                           _para("Interface", r["Interface"]) + _para("MACAddress", r["MACAddress"]) + "</Instance>"
                           for i, r in enumerate(st["rules"], 1))
            return self.xml(f"<OBJ_ACLCFG_ID>{rows}</OBJ_ACLCFG_ID>")
        return self.send("nf", 404)

    def do_POST(self):
        st = self.state
        p = urlsplit(self.path)
        q = dict(parse_qsl(p.query))
        raw = self.body()
        form = parse_qsl(raw, keep_blank_values=True)
        f = dict(form)
        if q.get("_tag") == "login_entry":
            good = hashlib.sha256((st["password"] + st["challenge"]).encode()).hexdigest()
            if f.get("Username") == st["user"] and f.get("Password") == good and f.get("_sessionTOKEN") == st["sess"]:
                st["logged"] = True
                return self.send(json.dumps({"sess_token": "x" + st["sess"], "login_need_refresh": True}))
            return self.send(json.dumps({"loginErrMsg": "Usuario o clave incorrectos", "lockingTime": 0}))
        if q.get("_tag") == "logout_entry":
            st["logged"] = False
            return self.send("{}")
        if not st["logged"]:
            return self.xml("", "SessionTimeout")
        # Firma Check = RSA(sha256hex(body)) y token de la vista al final
        from Crypto.Cipher import PKCS1_v1_5
        check = PKCS1_v1_5.new(st["rsa"]).decrypt(base64.b64decode(self.headers.get("Check", "")), None)
        if check != hashlib.sha256(raw.encode()).hexdigest().encode():
            return self.send("bad check", 400)
        if form[-1] != ("_sessionTOKEN", st["tmp"]):
            return self.xml("", "SessionTimeout")
        st["log"].append((q["_tag"], form))
        tag = q["_tag"]
        if tag == "wlan_wlansssidconf_lua.lua":
            from onuchanger.drivers.zte import aes_decrypt
            ap = st["aps"][f["_InstID"]]
            ap["ESSID"] = f["ESSID"]
            for k in ("BeaconType", "11iAuthMode", "11iEncryptType"):
                if f.get(k):
                    ap[k] = f[k]
            if f.get("KeyPassphrase"):
                kiv = PKCS1_v1_5.new(st["rsa"]).decrypt(base64.b64decode(f["encode"]), None).decode()
                k, iv = kiv.split("+")
                ap["psk"] = aes_decrypt(f["KeyPassphrase"], k, iv)
            return self.xml("")
        if tag == "wlan_macfilterrule_lua.lua":
            assert st.get("view") == "wlanAdvanced"
            if f["IF_ACTION"] == "Apply" and f["_InstID"] == "-1":
                assert ":".join(f[f"sub_MACAddress{i}"] for i in range(6)) == f["MACAddress"]
                if any(r["Name"] == f["Name"] for r in st["rules"]):
                    return self.xml("", "Name already exists")
                st["rules"].append({"Name": f["Name"], "Interface": f["Interface"], "MACAddress": f["MACAddress"]})
            elif f["IF_ACTION"] == "Delete":
                i = int(f["_InstID"].replace("DEV.ACL", "")) - 1
                st["rules"].pop(i)   # renumera, como el equipo
            return self.xml("")
        if tag == "wlan_macfilteraclpolicy_lua.lua":
            for i in range(int(f["_InstNum"])):
                st["policy"][f[f"_InstID_{i}"]] = f[f"ACLPolicy_{i}"]
            return self.xml("")
        return self.send("nf", 404)


# =========================================================================
# FiberHome
# =========================================================================

def fiberhome_state():
    return {
        "user": "user", "password": "Fh2024!", "acs": "abcdef6HTTa1234567bLVLzyxwvu",
        "lan": [{"MACAddress": "AA:BB:CC:33:33:33", "IPAddress": "192_point_168_point_1_point_5",
                 "HostName": "Galaxy-A14", "Active": "1", "AccessType": "2.4G"},
                {"MACAddress": "AA:BB:CC:44:44:44", "IPAddress": "192_point_168_point_1_point_6",
                 "HostName": "unknown", "Active": "1", "AccessType": "Ethernet"}],
        "enable": "0", "mode": "black", "filter": [],
        "sid": None, "logged": False, "next_index": 1, "log": [],
    }


class FiberhomeHandler(Base):
    def j(self, obj):
        return self.send(json.dumps(obj), ctype="application/json")

    def do_GET(self):
        st = self.state
        p = urlsplit(self.path)
        q = dict(parse_qsl(p.query))
        m = q.get("ajaxmethod")
        if p.path == "/":
            return self.send('<html><script src="/js/xhr.js"></script><script>var ajaxcgi="/cgi-bin/ajax";</script></html>')
        if m == "get_acs_random":
            return self.j({"acsRandom": st["acs"]})
        if m == "get_refresh_sessionid":
            st["sid"] = "%08X" % random.getrandbits(32)
            return self.j({"sessionid": st["sid"]})
        if not st["logged"]:
            return self.j({"session_valid": 0})
        if m == "get_lan_status":
            return self.j({"session_valid": 1, "get_lan_status": {"status": "success", "dhcp_user_list": st["lan"]}})
        if m == "get_ipv4_mac_filter_info":
            return self.j({"session_valid": 1, "ipv4_mac_filter_info": {
                "MACFEnable": st["enable"], "MACFMode": st["mode"],
                "mac_filter_data": [{"Enable": "1", "MAC": mac, "ipv4_mac_filter_index": idx}
                                    for idx, mac in st["filter"]]}})
        return self.send("nf", 404)

    def do_POST(self):
        st = self.state
        if urlsplit(self.path).query:
            return self.send("forbidden", 403)    # todo va en el cuerpo
        f = dict(parse_qsl(self.body(), keep_blank_values=True))
        if f.get("sessionid") != st["sid"]:
            return self.send("forbidden", 403)    # cada POST con sessionid recién pedido
        m = f.get("ajaxmethod")
        if m == "do_login":
            from Crypto.Cipher import AES
            key = st["acs"][6:22].encode()
            raw = AES.new(key, AES.MODE_CBC, key).decrypt(bytes.fromhex(f["loginpd"]))
            pw = raw[:-raw[-1]].decode(errors="replace")
            ok = f.get("username") == st["user"] and pw == st["password"]
            st["logged"] = ok
            return self.j({"session_valid": 1, "login_result": 0 if ok else 1})
        if not st["logged"]:
            return self.j({"session_valid": 0})
        st["log"].append(f)
        if m == "do_logout":
            st["logged"] = False
            return self.j({"session_valid": 1})
        if m == "set_ipv4_mac_filter_info":
            if f["action"] == "add":
                st["filter"].append((st["next_index"], f["MAC"]))
                st["next_index"] += 1
            elif f["action"] == "delete":
                st["filter"] = [(i, mac) for i, mac in st["filter"] if str(i) != f["ipv4_mac_filter_index"]]
            elif f["action"] == "enable":
                st["enable"], st["mode"] = f["ipv4_mac_filter_enable"], f["ipv4_mac_filter_mode"]
            return self.j({"session_valid": 1})
        return self.send("nf", 404)


# =========================================================================
# Realtek "boa" (V-SOL / OptiTimes): reproduce el SDK y una página de producción
# =========================================================================

def realtek_state(brand="V-SOL"):
    return {
        "brand": brand, "user": "admin", "password": "stdONU101",
        "logged": False, "csrf": None, "code": None, "idx": 0, "fails": 0,
        # wlan_idx 0 = 5 GHz y 1 = 2.4 GHz, como muchos RTL9607C con radio externa
        "wlan": {
            0: {"band": "2", "ssids": [{"ssid": "Familia-5G", "encrypt": 4, "u": 0, "u2": 2, "psk": "vieja5g123",
                                        "dot11w": 1, "sha": 1, "rekey": "86400"}],
                "ac_mode": 0, "ac": [], "clients": ["a4:c1:38:00:00:05"]},
            1: {"band": "1", "ssids": [{"ssid": "Familia", "encrypt": 6, "u": 3, "u2": 3, "psk": "vieja24g12",
                                        "dot11w": 0, "sha": 0, "rekey": "86400"},
                                       {"ssid": "Invitados", "encrypt": 0, "u": 0, "u2": 0, "psk": "",
                                        "dot11w": 0, "sha": 0, "rekey": "0"}],
                "ac_mode": 0, "ac": [], "clients": ["a4:c1:38:00:00:24", "a4:c1:38:00:00:25"]},
        },
        "log": [],
    }


def _code_png(code: str) -> bytes:
    """PNG con el código dibujado (y guardado en un trozo tEXt para que las pruebas lo lean)."""
    try:
        import io
        from PIL import Image, ImageDraw, PngImagePlugin
        im = Image.new("RGB", (120, 40), (235, 240, 250))
        d = ImageDraw.Draw(im)
        for i, ch in enumerate(code):
            d.text((14 + i * 26, 8 + (i % 2) * 6), ch, fill=(30 + i * 40, 40, 120), font_size=22)
        info = PngImagePlugin.PngInfo()
        info.add_text("code", code)
        buf = io.BytesIO()
        im.save(buf, "PNG", pnginfo=info)
        return buf.getvalue()
    except Exception:
        return b"\x89PNG\r\n\x1a\n" + b"tEXtcode\x00" + code.encode()


class RealtekHandler(Base):
    def csrf_input(self):
        self.state["csrf"] = "%08x" % random.getrandbits(32)
        return f'<input type="hidden" name="csrftoken" value="{self.state["csrf"]}">'

    def code_html(self):
        st = self.state
        if st.get("captcha_img"):   # modelos con imagen: el código NO está en la página
            return ('<input type="text" name="verification_code" maxlength="4">'
                    '<img id="imgcode" src="/boaform/admin/getCheckCode?r=1" onclick="this.src+=1">')
        return (f'<input type="text" name="verification_code"><input type="hidden" id="check_code" '
                f'value="{st["code"]}">')

    def login_page(self):
        st = self.state
        st["code"] = str(random.randint(1000, 9999))
        if st.get("v4"):    # firmware V4.0.0: username/password + challenge + postSecurityFlag
            return self.send("""<html><head><script src="/common.js"></script><script>
function setpass(obj){ obj.isclick = 1; postTableEncrypt(document.cmlogin.postSecurityFlag, document.cmlogin); }
</script></head><body><form action="/boaform/admin/formLogin" method="POST" name="cmlogin">
<input type="hidden" name="challenge"><div>XPON&nbsp;ONU</div>
<input type="text" name="username"><input type="password" name="password">
<input type="submit" value="Login" name="save" onclick="setpass(this)"><input type="reset" value="Reset" name="reset">
<input type="hidden" value="/admin/login.asp" name="submit-url"><input type="hidden" name="postSecurityFlag" value="">
</form></body></html>""")
        return self.send(f"""<html><head><title>{st['brand']} XPON ONU</title><script>
function on_submit(){{ with(document.forms[0]){{ username.value=username1.value; psd.value=psd1.value; submit(); }} }}
</script></head><body><form action=/boaform/admin/formLogin method=POST name="cmlogin">
<input type="text" name="username1" id="username1"><input type="password" name="psd1" id="psd1">
{self.code_html()}
<input name="button" type="button" onClick="on_submit();" value="Login">
<input type="hidden" name="username" id="username" value=''>
<input type="hidden" name="psd" id="psd" value=''>
<input type="hidden" name="sec_lang" value='0'>
{self.csrf_input()}</form></body></html>""")

    def do_GET(self):
        st = self.state
        p = urlsplit(self.path)
        q = dict(parse_qsl(p.query))
        if p.path == "/boaform/admin/getCheckCode":
            # "Imagen" del código: PNG mínimo con el código en un trozo de texto (tEXt)
            st["images"] = st.get("images", 0) + 1
            img = _code_png(st["code"])
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(img)))
            self.end_headers()
            self.wfile.write(img)
            return
        if p.path in ("/", "/admin/login.asp"):
            if not st["logged"]:
                return self.login_page()
            return self.send("<html><frameset><frame src=/admin/top.asp></frameset></html>")
        if not st["logged"]:
            return self.login_page()
        if p.path == "/boaform/admin/formWlanRedirect":
            idx = int(q["wlan_idx"])
            if idx in st["wlan"]:
                st["idx"] = idx
            self.send_response(302)
            self.send_header("Location", q["redirect-url"])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        w = st["wlan"][st["idx"]]
        if p.path == "/admin/wlbasic.asp":
            # Como la ONU real (V4.0.0): los selects se fijan por JavaScript al cargar
            cfg = w.setdefault("basic", {"band": "10" if w["band"] == "1" else "75", "chanwid": "3",
                                         "chan": "0" if w["band"] == "1" else "36", "txpower": 0})
            bands = ('<option value="0">2.4 GHz (B)</option><option value="1">2.4 GHz (G)</option>'
                     '<option value="7">2.4 GHz (N)</option><option value="10">2.4 GHz (B+G+N)</option>'
                     if w["band"] == "1" else
                     '<option value="3">5 GHz (A)</option><option value="11">5 GHz (A+N)</option>'
                     '<option value="75">5 GHz (A+N+AC)</option>')
            chans = "".join(f'<option value="{c}">{c or "Auto"}</option>' for c in
                            ([0] + list(range(1, 14)) if w["band"] == "1" else [0, 36, 40, 44, 149]))
            return self.send(f"""<html><head><script>var wlan_idx= {st['idx']};</script></head>
<body onload="on_init();"><form action=/boaform/admin/formWlanSetup method=POST name="wlanSetup">
<input type="checkbox" name="wlanDisabled" value=OFF><select size=1 name=band>{bands}</select>
<select name="mode"><option value="0" selected>AP</option><option value="1">Client</option></select>
<input type=button name="multipleAP" value="Multiple AP">
<input type=text name=ssid value="{w['ssids'][0]['ssid']}">
<select name="chanwid"><option value="0">20MHz</option><option value="1">40MHz</option><option value="3">20/40MHz</option></select>
<select name="ctlband"><option value="0">Upper</option><option value="1">Lower</option></select>
<select name="chan">{chans}</select>
<select name="txpower"><option value="0">100%</option><option value="1">70%</option><option value="2">50%</option></select>
<input type="text" name="tx_restrict" value="0"><input type="text" name="rx_restrict" value="0">
<select name="wl_limitstanum"><option value="0">Disabled</option><option value="1">Enabled</option></select>
<input type="text" name="wl_stanum" value="">
<input type="checkbox" name="repeaterEnabled" value="ON">
<input type="hidden" value="/admin/wlbasic.asp" name="submit-url">
<input type="submit" value="Apply Changes" name="save" onclick="return saveChanges(this)">
<input type="hidden" name="basicrates" value=0><input type="hidden" name="operrates" value=0>
<input type="hidden" name="wlan_idx" value={st['idx']}><input type="hidden" name="Band2G5GSupport" value={w['band']}>
{'<input type="hidden" name="postSecurityFlag" value="">' if st.get("v4") else self.csrf_input()}</form>
<script>
    regDomain=19
defaultChan={cfg['chan']}
document.wlanSetup.band.value = {cfg['band']};
document.wlanSetup.chanwid.value = {cfg['chanwid']};
document.wlanSetup.ctlband.value = 0;
document.wlanSetup.txpower.selectedIndex = {cfg['txpower']};
document.wlanSetup.wl_limitstanum.selectedIndex = 0;
document.wlanSetup.wl_stanum.disabled = true;
</script></body></html>""")
        if p.path == "/admin/wlwpa.asp":
            arrays = "".join(
                f"_wlan_mode[{k}]=0;\n\t_encrypt[{k}]={s['encrypt']};\n\t_enable1X[{k}]=0;\n\t_wpaAuth[{k}]=2;\n"
                f"\t_wpaPSKFormat[{k}]=0;\n" + ("" if st.get("no_psk_array") else
                f"\t_wpaPSK[{k}]='{__import__('base64').b64encode(s['psk'].encode()).decode() if st.get('v4') else s['psk']}';\n") +
                f"\t_wpaGroupRekeyTime[{k}]='{s['rekey']}';\n"
                f"\t_uCipher[{k}]={s['u']};\n\t_wpa2uCipher[{k}]={s['u2']};\n\t_wlan_isNmode[{k}]=1;\n"
                f"\t_dotIEEE80211W[{k}]={s['dot11w']};\n\t_sha256[{k}]={s['sha']};\n"
                for k, s in enumerate(w["ssids"]))
            opts = "".join(f'<option value="{i}">{s["ssid"]}</option>' for i, s in enumerate(w["ssids"]))
            return self.send(f"""<html><script>var _encrypt=new Array();
{arrays}ssid_num={len(w['ssids'])};
{"function loadKey(wpaPSK){ with(document.formEncrypt){ pskValue.value = decode64(wpaPSK); } }" if st.get("v4") else ""}</script>
<form action=/boaform/admin/formWlEncrypt method=POST name="formEncrypt">
<input type=hidden name="wlanDisabled" value={"ON" if w.get("disabled") else "OFF"}><input type=hidden name="isNmode" value=0>
<select name=wpaSSID>{opts}</select><select id="security_method" name="security_method"></select>
<input type="hidden" name="wepEnabled" value="ON" checked>
<input name="wpaAuth" type="radio" value="psk"><input type="checkbox" name="wpa2ciphersuite_a" value=1>
<input type="password" name="pskValue" value="{w['ssids'][0]['psk'] if st.get('no_psk_array') else ''}"><input id="radius_ip" name="radiusIP" value="0.0.0.0">
<input type="hidden" value="/admin/wlwpa.asp" name="submit-url">
<input type="hidden" name="wlan_idx" value={st['idx']}>{self.csrf_input() if not st.get("v4") else ""}
{'<input type="hidden" name="encodekey0" value=""><input type="hidden" name="encodepskValue" value=""><input type="submit" name="save" value="Apply Changes"><input type="hidden" name="postSecurityFlag" value="">' if st.get("v4") else ""}</form></html>""")
        if p.path == "/boaform/admin/formWirelessTbl":
            idx = int(q.get("wlan_idx", st["idx"]))
            rows = "".join(f"<tr bgcolor=#b7b7b7><td><font size=2>{m}</td><td><font size=2>10</td></tr>"
                           for m in st["wlan"][idx]["clients"]) or \
                "<tr bgcolor=#b7b7b7><td><font size=2>None</td><td><font size=2>---</td></tr>"
            return self.send(f"<html><form action=/boaform/admin/formWirelessTbl><table>{rows}</table></form></html>")
        if p.path == "/admin/dhcptbl.asp":
            rows = "".join(f"<tr bgcolor=#b7b7b7><td><font size=2>192.168.1.{30 + i}</td><td><font size=2>{m}</td>"
                           f"<td><font size=2>86000</td></tr>"
                           for i, m in enumerate(c for wl in st["wlan"].values() for c in wl["clients"]))
            return self.send(f"<html><form action=/boaform/formReflashClientTbl method=POST><table>{rows}</table>"
                             f"</form></html>")
        if p.path == "/admin/wlactrl.asp":
            rows = "".join(f'<tr><td align=center width="45%" bgcolor="#C0C0C0"><font size="2">{m}</td>\n'
                           f'<td align=center width="20%" bgcolor="#C0C0C0"><input type="checkbox" name="select{n}" '
                           f'value="ON"></td></tr>\n' for n, m in w["ac"])
            return self.send(f"""<html><form action=/boaform/admin/formWlAc method=POST name="formWlAcAdd">
<select size="1" name="wlanAcEnabled"><option value=0 >Disabled</option><option value=1 selected >Allow</option>
<option value=2 >Deny</option></select><input type="submit" value="Apply" name="setFilterMode">
<input type="text" name="mac" size="15" maxlength="12"><input type="submit" value="Add" name="addFilterMac">
<input type="hidden" value="/admin/wlactrl.asp" name="submit-url"><input type="hidden" name="wlan_idx" value={st['idx']}>
{self.csrf_input()}</form>
<form action=/boaform/admin/formWlAc method=POST name="formWlAcDel"><table>{rows}</table>
<input type="submit" value="Delete Selected" name="deleteSelFilterMac">
<input type="submit" value="Delete All" name="deleteAllFilterMac">
<input type="hidden" value="/admin/wlactrl.asp" name="submit-url"><input type="hidden" name="wlan_idx" value={st['idx']}>
<input type="hidden" name="csrftoken" value="{st['csrf']}"></form>
<script>document.formWlAcAdd.wlanAcEnabled.selectedIndex={w['ac_mode']}
</script></html>""")
        if p.path == "/admin/top.asp":
            return self.send(f"<html><form action=/boaform/admin/formLogout method=POST>{self.csrf_input()}</form></html>")
        return self.send("nf", 404)

    def err(self, msg):
        return self.send(f"<html><body><h4>ERROR: {msg}</h4><form><input type=button value=OK></form></body></html>")

    def ok(self, url):
        return self.send("<html><head><script>/* change setting successfully */</script></head><body>"
                         + "Change setting successfully!" + " " * 5000
                         + f"<form action={url}><input type=submit value=OK></form></body></html>")

    def do_POST(self):
        st = self.state
        p = urlsplit(self.path)
        raw = self.body()
        form = parse_qsl(raw, keep_blank_values=True)
        f = dict(form)
        if st.get("v4"):
            # La ONU recalcula la suma sobre el cuerpo recibido (sin postSecurityFlag)
            from onuchanger.drivers.realtek import post_security_flag
            head, _, flag = raw.rpartition("&postSecurityFlag=")
            data = [tuple(kv.split("=", 1)) for kv in head.split("&") if kv]
            from urllib.parse import unquote_plus
            got = post_security_flag([(k, unquote_plus(v)) for k, v in data])
            if not flag or str(got) != flag:
                st["bad_flags"] = st.get("bad_flags", 0) + 1
                return self.err("postSecurityFlag check failed")
        if p.path == "/boaform/admin/formLogin" and st.get("v4"):
            if f.get("username") == st["user"] and f.get("password") == st["password"] and f.get("save") == "Login":
                st["logged"] = True
                return self.send("<html><script>top.location='/';</script></html>")
            st["fails"] += 1
            return self.login_page()
        if p.path == "/boaform/admin/formLogin":
            ok = (f.get("username") == st["user"] and f.get("psd") == st["password"]
                  and f.get("verification_code") == st["code"] and f.get("csrftoken") == st["csrf"])
            if not ok:
                st["fails"] += 1
                return self.login_page()
            st["logged"] = True
            return self.send("<html><script>top.location='/';</script></html>")
        if not st["logged"]:
            return self.login_page()
        if not st.get("v4") and f.get("csrftoken") != st["csrf"]:
            return self.err("csrf token invalid")
        if p.path == "/boaform/admin/formLogout":
            st["logged"] = False
            return self.send("bye")
        st["log"].append((p.path, form))
        idx = int(f.get("wlan_idx", st["idx"]))
        w = st["wlan"][idx]
        if p.path == "/boaform/admin/formWlEncrypt":
            # Lógica de fmwlan.c (SDK Realtek)
            if not f.get("wpaSSID"):
                return self.err("No SSID type")
            s = w["ssids"][int(f["wpaSSID"])]
            if not f.get("security_method"):
                return self.err("No encryption")
            enc = int(f["security_method"])
            s["encrypt"] = enc
            if enc in (2, 6):
                v = 0
                if f.get("ciphersuite_t"):
                    v |= 1 if f["ciphersuite_t"] == "1" else 0
                    v |= 2 if f.get("ciphersuite_a") == "1" else 0
                    v = v or 1
                elif enc == 6:
                    v = 3
                s["u"] = v
            else:
                s["u"] = 0
            if enc in (4, 6):
                v = 0
                if f.get("wpa2ciphersuite_t"):
                    v |= 1 if f["wpa2ciphersuite_t"] == "1" else 0
                    v |= 2 if f.get("wpa2ciphersuite_a") == "1" else 0
                    v = v or 2
                elif enc == 6:
                    v = 3
                elif enc == 4:
                    v = 2
                s["u2"] = v
            else:
                s["u2"] = 0
            if enc == 4:
                if not f.get("dotIEEE80211W"):
                    return self.err("80211w")
                s["dot11w"] = int(f["dotIEEE80211W"])
                if s["dot11w"] == 1:
                    if not f.get("sha256"):
                        return self.err("sha256")
                    s["sha"] = int(f["sha256"])
            if st.get("v4") and f.get("wpaAuth") == "psk":
                import base64
                if "pskValue" in f or not f.get("encodepskValue"):
                    return self.err("Invalid PSK value")
                f["pskValue"] = base64.b64decode(f["encodepskValue"]).decode()
            if f.get("wpaAuth") == "psk":
                if not f.get("pskFormat"):
                    return self.err("No PSK format")
                if not 0 < len(f.get("pskValue", "")) < 64:
                    return self.err("Invalid PSK value")
                s["psk"] = f["pskValue"]
            if f.get("gk_rekey"):
                s["rekey"] = f["gk_rekey"]
            return self.ok(f.get("submit-url", "/"))
        if p.path == "/boaform/admin/formWlanSetup":
            cfg = w.get("basic") or {}
            # Rechaza si el formulario cambia algo más que el nombre (como haría un reenvío mal hecho)
            want = {"band": cfg.get("band"), "chanwid": cfg.get("chanwid"), "chan": cfg.get("chan"),
                    "txpower": str(cfg.get("txpower", 0)), "mode": "0", "wl_limitstanum": "0"}
            bad = {k: (f.get(k), v) for k, v in want.items() if v is not None and f.get(k) != v}
            band = int(f.get("band", "0")) + 1      # misma fórmula que saveChanges() de la ONU
            exp_basic = 0
            if (band & 2) or (band & 4):
                exp_basic = 0 if band & 1 else 0x1F0
            if band & 1:
                exp_basic |= 0xF
            if band & 8:
                exp_basic = 0xF if band & 1 else 0x1F0 if band & 2 else 0xF
            if bad or "ctlband" in f or "wl_stanum" in f or "wlanDisabled" in f or not f.get("ssid") \
                    or f.get("basicrates") != str(exp_basic) or f.get("Band2G5GSupport") != str(w["band"]):
                st["bad_basic"] = bad or dict(f)
                return self.err("invalid basic settings")
            w["ssids"][0]["ssid"] = f["ssid"]
            return self.ok("/admin/wlbasic.asp")
        if p.path == "/boaform/admin/formWlAc":
            if f.get("setFilterMode"):
                w["ac_mode"] = int(f["wlanAcEnabled"][0])
                return self.ok("/admin/wlactrl.asp")
            if f.get("addFilterMac"):
                mac = f.get("mac", "")
                if len(mac) != 12:
                    return self.err("Invalid MAC address")
                mac = ":".join(mac[i:i + 2] for i in range(0, 12, 2)).lower()
                if any(m == mac for _, m in w["ac"]):
                    return self.err("Entry already exists")
                nxt = max([n for _, wl in st["wlan"].items() for n, _ in wl["ac"]] or [-1]) + 1
                w["ac"].append((nxt, mac))
            if f.get("deleteSelFilterMac"):
                before = len(w["ac"])
                w["ac"] = [(n, m) for n, m in w["ac"] if f.get(f"select{n}") != "ON"]
                if len(w["ac"]) == before:
                    return self.err("There is no item selected to delete!")
            return self.ok("/admin/wlactrl.asp")
        return self.send("nf", 404)


# --- ZTE con panel antiguo (.gch), p. ej. F670L con firmware viejo -----------------------
def zte_legacy_state():
    return {"user": "admin", "password": "ClaveZTE1", "token": 40, "sid": "", "sess": "8812345",
            "fails": 0, "locked": False, "applies": [],
            "aps": {0: {"ESSID": "ZTE-Casa", "Enable": "1", "_InstID": "DEV.WIFI.AP1", "KeyPassphrase": "Vieja2G123"},
                    1: {"ESSID": "ZTE-Invitado", "Enable": "0", "_InstID": "DEV.WIFI.AP2", "KeyPassphrase": ""},
                    4: {"ESSID": "ZTE-Casa-5G", "Enable": "1", "_InstID": "DEV.WIFI.AP5", "KeyPassphrase": "Vieja5G123"}},
            "lan": [("AA:BB:CC:00:00:01", "192.168.1.5", "celular", "SSID1"),
                    ("AA:BB:CC:00:00:02", "192.168.1.6", "tv", "SSID5"),
                    ("AA:BB:CC:00:00:03", "192.168.1.7", "pc", "LAN1")]}


class ZteLegacyHandler(Base):
    def _logged(self):
        st = self.state
        return st["sid"] and f"SID={st['sid']}" in (self.headers.get("Cookie") or "")

    def login_page(self, msg=""):
        st = self.state
        st["token"] += 1                      # el token cambia en cada petición
        return self.send(f"""<html><head><title>F670L</title>
<script src="/js/sha256.js"></script></head><body>
<form name="fLogin" method="post" action="">
<input type="hidden" name="Frm_Logintoken" id="Frm_Logintoken" value="">
<input type="hidden" name="UserRandomNum" id="UserRandomNum" value="">
<input type="text" name="Frm_Username" id="Frm_Username"><input type="password" name="Frm_Password" id="Frm_Password">
{'<input type="text" name="Validatecode" id="Validatecode"><img id="imgcode" src="/getValidateCode.gch">' if st.get("captcha") else ""}
</form><script>getObj("Frm_Logintoken").value = "{st['token']}";
function Login(){{ var r = Math.round(Math.random()*89999999)+10000000; getObj("UserRandomNum").value = r;
 getObj("Password").value = sha256(getObj("Frm_Password").value + r); }}</script>
<div>{msg}</div></body></html>""")

    def tm(self, rows):
        return "\n".join(f"Transfer_meaning('{k}{i}','{v}');" for i, d in rows for k, v in d.items())

    def page(self, name):
        st = self.state
        alt = st.get("alt")
        if alt:   # firmware con otros nombres de página y una sola red sin número de instancia
            if name == alt.get("ssid"):
                a = st["aps"][0]
                return self.send(f"<html><script>var session_token = '{st['sess']}';"
                                 f"Transfer_meaning('SSID','{a['ESSID']}');Transfer_meaning('_InstID','{a['_InstID']}');"
                                 f"Transfer_meaning('Enable','1');</script><form><input type=hidden name=IF_ACTION>"
                                 f"<input type=hidden name=SSID></form></html>")
            if name == alt.get("sec"):
                a = st["aps"][0]
                return self.send(f"<html><script>Transfer_meaning('KeyPassphrase','{a['KeyPassphrase']}');"
                                 f"Transfer_meaning('_InstID','{a['_InstID']}');</script></html>")
            if name.startswith("net_wlanm"):
                return self.send("<html>no</html>", 404)
        if name == "net_wlanm_essid1_t.gch":
            rows = [(i, {"ESSID": a["ESSID"], "Enable": a["Enable"], "_InstID": a["_InstID"]}) for i, a in st["aps"].items()]
            fields = ["ESSID", "Enable", "ESSIDHideEnable"]
        elif name == "net_wlanm_secrity1_t.gch":
            rows = [(i, {"KeyPassphrase": a["KeyPassphrase"], "BeaconType": "WPAand11i", "_InstID": a["_InstID"]})
                    for i, a in st["aps"].items()]
            fields = ["BeaconType", "WPAAuthMode", "KeyPassphrase"]
        elif name == "status_lan_info_t.gch":
            rows = [(i, {"MACAddr": m, "IPAddr": ip, "HostName": h, "PhyPortName": p}) for i, (m, ip, h, p) in enumerate(st["lan"])]
            return self.send("<html><script>" + self.tm(rows) + "</script>" + "x" * 1200 + "</html>")
        else:
            return self.send("<html>no</html>", 404)
        inputs = "".join(f'<input type="hidden" name="{f}" value="">' for f in fields)
        return self.send(f"""<html><script>var session_token = "{st['sess']}";
{self.tm(rows)}</script>
<form name="fSubmit" method="post" action="">
<input type="hidden" name="IF_ACTION" value=""><input type="hidden" name="IF_ERRORSTR" value="SUCC">
<input type="hidden" name="IF_ERRORPARAM" value="SUCC"><input type="hidden" name="IF_ERRORTYPE" value="-1">
<input type="hidden" name="_InstID" value="">{inputs}
<input type="hidden" name="_SESSION_TOKEN" value="">
<input type="text" name="Frm_ESSID" id="Frm_ESSID"></form></html>""")

    def do_GET(self):
        st = self.state
        p = urlparse(self.path)
        if p.path == "/":
            return self.login_page()
        if p.path == "/getValidateCode.gch":
            st["vcode"] = "%04d" % random.randint(0, 9999)
            st["images"] = st.get("images", 0) + 1
            img = _code_png(st["vcode"])
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(img)))
            self.end_headers()
            self.wfile.write(img)
            return
        if not self._logged():
            return self.login_page()
        if p.path == "/template.gch":
            menu = "".join(f"<a href=\"getpage.gch?pid=1002&nextpage={n}\">x</a>"
                           for n in (st.get("alt") or {}).get("menu", ()))
            return self.send(f"<html><script>var session_token = '{st['sess']}';</script>{menu}</html>")
        if p.path == "/getpage.gch":
            return self.page(parse_qs(p.query).get("nextpage", [""])[0])
        return self.send("no", 404)

    def do_POST(self):
        st = self.state
        p = urlparse(self.path)
        f = {k: v[0] for k, v in parse_qs(self.body(), keep_blank_values=True).items()}
        if p.path == "/":
            if f.get("logout"):
                st["sid"] = ""
                return self.send("ok")
            if st["locked"]:
                return self.login_page("You have login failed for three times")
            ok_token = f.get("Frm_Logintoken") == str(st["token"])
            expect = hashlib.sha256((st["password"] + f.get("UserRandomNum", "")).encode()).hexdigest()
            code_ok = not st.get("captcha") or (f.get("Validatecode") and f.get("Validatecode") == st.get("vcode"))
            if st.get("captcha") and not code_ok:
                return self.login_page("Error")
            if f.get("action") == "login" and ok_token and f.get("Username") == st["user"] and f.get("Password") == expect:
                st["sid"] = "S" + str(st["token"])
                st["fails"] = 0
                self.send_response(302)
                self.send_header("Location", "/start.ghtml")
                self.send_header("Set-Cookie", f"SID={st['sid']}; path=/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            st["fails"] += 1
            st["locked"] = st["fails"] >= 3
            return self.login_page("User information is error")
        if not self._logged():
            return self.login_page()
        if p.path == "/getpage.gch":
            name = parse_qs(p.query).get("nextpage", [""])[0]
            st["applies"].append((name, f))
            if f.get("_SESSION_TOKEN") != st["sess"] or f.get("IF_ACTION") != "apply":
                return self.send("<script>Transfer_meaning('IF_ERRORSTR','SessionTokenError');</script>")
            ap = next((a for a in st["aps"].values() if a["_InstID"] == f.get("_InstID")), None)
            if ap is None:
                return self.send("<script>Transfer_meaning('IF_ERRORSTR','InstIDError');</script>")
            if st.get("alt") and "SSID" in f:
                ap["ESSID"] = f["SSID"]
            for k in ("ESSID", "KeyPassphrase"):
                if k in f and (name.startswith(("net_wlanm_essid", "net_wlan_basic")) if k == "ESSID" else name.startswith(("net_wlanm_secrity", "net_wlan_secu"))):
                    ap[k] = f[k]
            return self.page(name)
        return self.send("no", 404)
