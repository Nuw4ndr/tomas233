"""python -m cadenas"""

import argparse
import os
from pathlib import Path

import uvicorn

from .proveedores import Fal, Simulado
from .servidor import crear_app


def cargar_env(ruta: Path):
    """Lee un .env sencillo sin pisar las variables que ya existan."""
    if not ruta.is_file():
        return
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        nombre, igual, valor = linea.partition("=")
        valor = valor.strip().strip("\"'")
        if igual and valor and not nombre.lstrip().startswith("#"):
            os.environ.setdefault(nombre.strip(), valor)


def main():
    p = argparse.ArgumentParser(prog="cadenas", description=__doc__)
    p.add_argument("--puerto", type=int, default=8233)
    p.add_argument("--simular", action="store_true", help="no llamar a fal.ai aunque haya clave")
    args = p.parse_args()

    cargar_env(Path(".env"))
    clave = os.environ.get("FAL_KEY", "").strip()
    url = f"http://localhost:{args.puerto}"
    if clave and not args.simular:
        proveedor = Fal(clave)
        print("Modo real: cada generación gasta saldo de fal.ai.")
    else:
        proveedor = Simulado(url)
        print("Modo simulación: no se llama a fal.ai y no se gasta nada.")
    print(f"Abre {url}")
    uvicorn.run(crear_app(proveedor), host="127.0.0.1", port=args.puerto, log_level="warning")


if __name__ == "__main__":
    main()
