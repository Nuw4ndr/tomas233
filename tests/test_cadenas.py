import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from cadenas.base import Cancelada, ErrorCadena
from cadenas.catalogo import CADENAS
from cadenas.modelos import MODELOS, coste_avatar_turbo
from cadenas.proveedores import Fal, Simulado
from cadenas.servidor import crear_app

BASE = "http://localhost"
RUTA = "/tomas233/avatar-voz"
FOTO = "https://example.com/foto.png"
VOZ = "heygen/heygen-voice/turbo"
VIDEO = "heygen/avatar-6/turbo/image-to-video"


class Espia(Simulado):
    """Simulación que apunta las llamadas y permite provocar fallos."""

    def __init__(self, fallos=(), respuestas=None, espera=0.0):
        super().__init__(BASE, espera)
        self.fallos, self.respuestas, self.llamadas = fallos, respuestas or {}, []

    def llamar(self, modelo, argumentos, cancelar, log):
        self.llamadas.append((modelo, argumentos))
        if modelo in self.fallos:
            raise ErrorCadena("saturado")
        r = super().llamar(modelo, argumentos, cancelar, log)
        return r | self.respuestas.get(modelo, {})


def cliente(proveedor):
    return TestClient(crear_app(proveedor), base_url=BASE)


def completar(http, entrada):
    r = http.post(RUTA, json=entrada)
    assert r.status_code == 200, r.text
    p = r.json()
    limite = time.monotonic() + 5
    while p["status"] != "COMPLETED":
        assert time.monotonic() < limite
        time.sleep(0.01)
        p = http.get(p["status_url"]).json()
    return p, http.get(p["response_url"])


def pasos(p):
    return [s["status"] for s in p["steps"]]


def test_cadena_completa_pasa_la_voz_clonada_al_avatar():
    espia = Espia()
    p, r = completar(
        cliente(espia),
        {"image_url": FOTO, "text": "Hola a todos", "reference_audio_url": "https://example.com/v.mp3"},
    )
    assert r.status_code == 200 and pasos(p) == ["COMPLETED", "COMPLETED"]
    (m1, voz), (m2, video) = espia.llamadas
    assert (m1, m2) == (VOZ, VIDEO)
    assert voz == {"text": "Hola a todos", "language": "es", "expressiveness_boost": 1.0,
                   "reference_audio_url": "https://example.com/v.mp3"}
    assert video == {"image_url": FOTO, "audio_url": r.json()["audio"]["url"],
                     "resolution": "1080p", "motion_expressiveness": "default"}
    assert r.json()["video"]["url"].endswith(".mp4")


def test_solo_voz_y_despues_video_sin_pagar_la_voz_dos_veces():
    espia = Espia()
    http = cliente(espia)
    p, r = completar(http, {"text": "Hola", "stop_after": "voice"})
    assert r.json()["video"] is None and pasos(p) == ["COMPLETED", "SKIPPED"]
    p, r = completar(http, {"image_url": FOTO, "speech_audio_url": r.json()["audio"]["url"]})
    assert pasos(p) == ["SKIPPED", "COMPLETED"]
    assert [m for m, _ in espia.llamadas] == [VOZ, VIDEO]


def test_si_falla_el_video_se_conserva_la_voz():
    p, r = completar(cliente(Espia(fallos=[VIDEO])), {"image_url": FOTO, "text": "Hola"})
    assert r.status_code == 422 and p["error"] == "saturado"
    assert r.json()["partial"]["audio"]["url"] and pasos(p) == ["COMPLETED", "FAILED"]


def test_el_tope_corta_antes_de_empezar():
    espia = Espia()
    _, r = completar(cliente(espia), {"image_url": FOTO, "text": "a" * 900})
    assert r.status_code == 422 and espia.llamadas == []


def test_el_tope_corta_antes_del_video_si_el_audio_sale_largo():
    espia = Espia(respuestas={VOZ: {"duration": 60.0}})
    _, r = completar(cliente(espia), {"image_url": FOTO, "text": "Hola"})
    assert r.status_code == 422 and [m for m, _ in espia.llamadas] == [VOZ]


def test_cancelar():
    espia = Espia(espera=5)
    http = cliente(espia)
    p = http.post(RUTA, json={"image_url": FOTO, "text": "Hola"}).json()
    assert http.put(p["cancel_url"]).status_code == 202
    while (p := http.get(p["status_url"]).json())["status"] != "COMPLETED":
        time.sleep(0.01)
    assert "cancelado" in p["error"] and len(espia.llamadas) <= 1
    assert http.put(p["cancel_url"]).status_code == 400


@pytest.mark.parametrize(
    "entrada",
    [
        {},
        {"text": "Hola"},
        {"image_url": FOTO},
        {"image_url": "file:///etc/passwd", "text": "Hola"},
        {"image_url": FOTO, "text": "Hola", "language": "klingon"},
        {"stop_after": "voice", "speech_audio_url": FOTO},
    ],
)
def test_entradas_no_validas(entrada):
    assert cliente(Espia()).post(RUTA, json=entrada).status_code == 422


def test_otra_web_no_puede_gastar_saldo():
    http = cliente(Espia())
    datos = {"text": "Hola", "stop_after": "voice"}
    assert http.post(RUTA, json=datos, headers={"Origin": "https://malo.example"}).status_code == 403
    assert http.post(RUTA, json=datos, headers={"Origin": BASE}).status_code == 200
    assert http.get("/api/cadenas", headers={"Host": "malo.example"}).status_code == 400


def test_subidas():
    http = cliente(Espia())
    r = http.post("/api/archivos?nombre=f.png", content=b"png", headers={"Content-Type": "image/png"})
    assert http.get(r.json()["url"]).content == b"png"
    assert http.post("/api/archivos", content=b"x", headers={"Content-Type": "text/html"}).status_code == 415


def test_segundos_enteros():
    assert coste_avatar_turbo(7.1) == pytest.approx(0.40)
    assert coste_avatar_turbo(7.1, "2k") == pytest.approx(0.70)


def test_catalogo_coherente():
    """Se aplica a toda cadena nueva: modelos conocidos, API publicada y ejemplos válidos."""
    http = cliente(Espia())
    rutas = http.get("/openapi.json").json()["paths"]
    for cadena, ficha in zip(CADENAS, http.get("/api/cadenas").json()["cadenas"], strict=True):
        assert f"/{cadena.id}" in rutas
        assert all(p.modelo in MODELOS for p in cadena.pasos)
        assert ficha["ejemplos"]
        for ejemplo in ficha["ejemplos"]:
            falta = {campo: FOTO for campo in ejemplo["falta"]}
            cadena.Entrada.model_validate(ejemplo["entrada"] | falta)


# --- fal.ai con la red simulada ---


def fal_falso(responder):
    fal = Fal("clave")
    fal._cliente.__dict__["_client"] = httpx.Client(transport=httpx.MockTransport(responder))
    return fal


def test_fal_envia_una_vez_y_recoge():
    vistas = []

    def responder(req):
        vistas.append((req.method, req.url.path))
        base = "https://queue.fal.run/x/requests/1"
        if req.method == "POST":
            return httpx.Response(200, json={"request_id": "1", "response_url": base,
                                             "status_url": base + "/status", "cancel_url": base + "/cancel"})
        if req.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED", "logs": None, "metrics": {}})
        return httpx.Response(200, json={"ok": True})

    assert fal_falso(responder).llamar(VOZ, {}, threading.Event(), print) == {"ok": True}
    assert vistas[0] == ("POST", "/" + VOZ) and [m for m, _ in vistas].count("POST") == 1


def test_fal_no_reenvia_si_salta_un_timeout():
    envios = []

    def responder(req):
        envios.append(1)
        raise httpx.ReadTimeout("lento", request=req)

    with pytest.raises(ErrorCadena):
        fal_falso(responder).llamar(VIDEO, {}, threading.Event(), print)
    assert len(envios) == 1


def test_fal_cancela_el_trabajo_en_marcha():
    metodos = []

    def responder(req):
        metodos.append(req.method)
        base = "https://queue.fal.run/x/requests/1"
        if req.method == "GET":
            return httpx.Response(200, json={"status": "IN_PROGRESS", "logs": None})
        return httpx.Response(200, json={"request_id": "1", "response_url": base,
                                         "status_url": base + "/status", "cancel_url": base + "/cancel"})

    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(Cancelada):
        fal_falso(responder).llamar(VIDEO, {}, cancelar, print)
    assert metodos[-1] == "PUT"
