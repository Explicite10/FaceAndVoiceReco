"""Dispositivo con el que se hizo la prueba: tipo, marca, modelo, sistema y navegador.

Solo informativo (soporte: saber en que telefonos falla). Lo reporta el navegador,
asi que se puede falsear: nunca se usa para aprobar o rechazar.

La pagina manda lo que sabe. En Android con Chrome, Edge o Samsung Internet trae
el modelo (p. ej. "SM-S936B") gracias a los Client Hints; Safari y Firefox no los
tienen, y Apple no expone el modelo del iPhone. Lo que falte se completa con el
user agent, asi que tambien funciona con una pagina vieja en cache.
"""
import re

CAMPOS = ("tipo", "marca", "modelo", "nombre", "sistema", "version_sistema", "navegador", "version_navegador")
TIPOS = ("telefono", "tablet", "computadora")

# Prefijo del modelo -> marca, para los modelos que llegan sin marca (Client Hints solo da el modelo).
_MARCAS = (
    (r"^SM-|^SC-|^SCG|^GT-", "Samsung"),
    (r"^Pixel", "Google"),
    (r"^moto|^XT\d", "Motorola"),
    (r"^Redmi|^POCO|^M\d{4}|^2\d{3}[0-9A-Z]{4,}|^Mi ", "Xiaomi"),
    (r"^CPH|^OPPO", "OPPO"),
    (r"^RMX", "Realme"),
    (r"^V2\d{3}|^vivo", "vivo"),
    (r"^[A-Z]{3}-[A-Z]?\d|^HUAWEI", "Huawei"),
    (r"^Infinix|^X6\d{2}", "Infinix"),
    (r"^TECNO", "TECNO"),
    (r"^ZTE|^Blade", "ZTE"),
    (r"^LM-|^LG", "LG"),
    (r"^Nokia|^TA-", "Nokia"),
    (r"^Honor|^HONOR", "Honor"),
)

# Codigo de Samsung (sin la letra de region del final) -> nombre comercial. Los mas comunes;
# los que no esten aqui se quedan solo con el codigo.
_SAMSUNG = {
    "SM-S931": "Galaxy S25", "SM-S936": "Galaxy S25+", "SM-S938": "Galaxy S25 Ultra", "SM-S937": "Galaxy S25 Edge",
    "SM-S921": "Galaxy S24", "SM-S926": "Galaxy S24+", "SM-S928": "Galaxy S24 Ultra", "SM-S721": "Galaxy S24 FE",
    "SM-S911": "Galaxy S23", "SM-S916": "Galaxy S23+", "SM-S918": "Galaxy S23 Ultra", "SM-S711": "Galaxy S23 FE",
    "SM-S901": "Galaxy S22", "SM-S906": "Galaxy S22+", "SM-S908": "Galaxy S22 Ultra",
    "SM-G991": "Galaxy S21", "SM-G996": "Galaxy S21+", "SM-G998": "Galaxy S21 Ultra", "SM-G990": "Galaxy S21 FE",
    "SM-F741": "Galaxy Z Flip6", "SM-F956": "Galaxy Z Fold6", "SM-F731": "Galaxy Z Flip5", "SM-F946": "Galaxy Z Fold5",
    "SM-A566": "Galaxy A56", "SM-A366": "Galaxy A36", "SM-A266": "Galaxy A26", "SM-A165": "Galaxy A16",
    "SM-A166": "Galaxy A16 5G", "SM-A065": "Galaxy A06",
    "SM-A556": "Galaxy A55", "SM-A356": "Galaxy A35", "SM-A256": "Galaxy A25", "SM-A155": "Galaxy A15",
    "SM-A156": "Galaxy A15 5G", "SM-A055": "Galaxy A05", "SM-A057": "Galaxy A05s",
    "SM-A546": "Galaxy A54", "SM-A346": "Galaxy A34", "SM-A245": "Galaxy A24", "SM-A145": "Galaxy A14",
    "SM-A146": "Galaxy A14 5G", "SM-A045": "Galaxy A04", "SM-A047": "Galaxy A04s",
    "SM-A536": "Galaxy A53", "SM-A336": "Galaxy A33", "SM-A235": "Galaxy A23", "SM-A135": "Galaxy A13",
    "SM-A035": "Galaxy A03", "SM-A037": "Galaxy A03s",
    "SM-M156": "Galaxy M15", "SM-M356": "Galaxy M35",
}


def _texto(valor, largo: int = 60) -> str | None:
    if not isinstance(valor, str):
        return None
    valor = re.sub(r"\s+", " ", valor).strip()
    return valor[:largo] or None


def _del_agente(agente: str) -> dict:
    """Lo que se puede sacar del user agent."""
    d: dict = {}
    if m := re.search(r"\b(iPhone|iPad|iPod)\b", agente):
        d.update(marca="Apple", modelo=m.group(1), sistema="iOS" if m.group(1) != "iPad" else "iPadOS",
                 tipo="tablet" if m.group(1) == "iPad" else "telefono")
        if v := re.search(r"OS (\d+(?:_\d+)*) like Mac OS X", agente):
            d["version_sistema"] = v.group(1).replace("_", ".")
    elif m := re.search(r"Android (\d+(?:\.\d+)*)(?:; ([^;)]+))?", agente):
        d.update(sistema="Android", tipo="telefono" if "Mobile" in agente else "tablet")
        modelo = (m.group(2) or "").split(" Build/")[0].strip()
        # Chrome congela el user agent en "Android 10; K": ni la version ni el modelo son reales.
        if modelo != "K":
            d["version_sistema"] = m.group(1)
            if modelo and modelo not in ("Mobile", "Tablet") and not modelo.startswith("rv:"):
                d["modelo"] = modelo
    elif "Windows NT" in agente:
        d.update(sistema="Windows", tipo="computadora")
        if "Windows NT 10.0" in agente:
            d["version_sistema"] = "10/11"  # el user agent no los distingue
    elif "Macintosh" in agente or "Mac OS X" in agente:
        d.update(sistema="macOS", tipo="computadora", marca="Apple")
    elif "CrOS" in agente:
        d.update(sistema="ChromeOS", tipo="computadora")
    elif "Linux" in agente:
        d.update(sistema="Linux", tipo="computadora")

    # El orden importa: Edge, Opera y Samsung Internet tambien dicen "Chrome".
    for patron, nombre in ((r"EdgA?/(\d+)", "Edge"), (r"EdgiOS/(\d+)", "Edge"), (r"OPR/(\d+)", "Opera"),
                           (r"SamsungBrowser/(\d+)", "Samsung Internet"), (r"CriOS/(\d+)", "Chrome"),
                           (r"FxiOS/(\d+)", "Firefox"), (r"Firefox/(\d+)", "Firefox"),
                           (r"Chrome/(\d+)", "Chrome"), (r"Version/(\d+(?:\.\d+)?).*Safari/", "Safari")):
        if v := re.search(patron, agente):
            d.update(navegador=nombre, version_navegador=v.group(1))
            break
    return d


def _marca(modelo: str | None) -> str | None:
    if not modelo:
        return None
    for patron, marca in _MARCAS:
        if re.search(patron, modelo, re.I):
            return marca
    return None


def _nombre(marca: str | None, modelo: str | None) -> str | None:
    if marca == "Samsung" and modelo:
        clave = re.match(r"SM-[A-Z]\d{3}", modelo.upper())
        if clave and clave.group(0) in _SAMSUNG:
            return f"Samsung {_SAMSUNG[clave.group(0)]}"
    if marca == "Google" and modelo:
        return f"Google {modelo}"
    return None


def armar(reportado, agente: str) -> dict:
    """Junta lo que manda la pagina con lo que dice el user agent. Siempre trae todos los campos."""
    reportado = reportado if isinstance(reportado, dict) else {}
    d = {k: _texto(reportado.get(k)) for k in CAMPOS}
    if d["tipo"] not in TIPOS:
        d["tipo"] = None
    for k, v in _del_agente(agente or "").items():
        d[k] = d[k] or v
    d["marca"] = d["marca"] or _marca(d["modelo"])
    d["nombre"] = _nombre(d["marca"], d["modelo"])  # solo de la tabla, nunca lo que mande la pagina
    return d
