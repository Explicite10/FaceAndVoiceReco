from app.services.dispositivo import CAMPOS, armar

CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Mobile Safari/537.36"


def test_samsung_con_client_hints():
    d = armar({"tipo": "telefono", "modelo": "SM-S936B", "sistema": "Android", "version_sistema": "17"}, CHROME_ANDROID)
    assert (d["marca"], d["nombre"], d["navegador"]) == ("Samsung", "Samsung Galaxy S25+", "Chrome")


def test_user_agent_congelado_de_chrome_no_inventa_version_ni_modelo():
    d = armar(None, CHROME_ANDROID)
    assert d["sistema"] == "Android" and d["version_sistema"] is None and d["modelo"] is None


def test_iphone_y_computadoras():
    iphone = armar(None, "Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 "
                         "(KHTML, like Gecko) Version/19.1 Mobile/15E148 Safari/604.1")
    assert (iphone["tipo"], iphone["marca"], iphone["sistema"], iphone["version_sistema"]) == ("telefono", "Apple", "iOS", "19.1")
    edge = armar(None, "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0")
    assert (edge["tipo"], edge["sistema"], edge["navegador"]) == ("computadora", "Windows", "Edge")


def test_datos_raros_no_rompen():
    d = armar({"tipo": "nave", "modelo": 123, "nombre": "x" * 500}, "")
    assert set(d) == set(CAMPOS) and d["tipo"] is None and d["modelo"] is None and d["nombre"] is None
