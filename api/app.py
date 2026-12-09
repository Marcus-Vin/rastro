"""A API do Rastro. Etapa 1: a conexão com o Neo4j, o esquema e a rota de saúde."""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Response

from api import esquema
from rastro.policia import grafo

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
log = logging.getLogger("rastro.api")


class Grafo:
    """Uma conexão por processo; na primeira, aplica o esquema. Se o banco cair, tenta de novo na próxima."""

    def __init__(self) -> None:
        self._driver = None
        self._trava = threading.Lock()

    def driver(self):
        with self._trava:
            if self._driver is None:
                driver = grafo.conectar()
                try:
                    esquema.aplicar(driver)
                except Exception:
                    driver.close()
                    raise
                self._driver = driver
            return self._driver

    def fechar(self) -> None:
        with self._trava:
            if self._driver is not None:
                self._driver.close()
                self._driver = None


def _configurado() -> bool:
    return bool(os.environ.get("NEO4J_URI", "").strip())


@asynccontextmanager
async def _ciclo(app: FastAPI):
    app.state.grafo = Grafo()
    if _configurado():
        try:
            app.state.grafo.driver()
        except Exception as erro:
            # a API sobe mesmo com o banco fora; a saúde mostra o problema
            log.warning("Neo4j fora do ar na subida (%s)", type(erro).__name__)
    yield
    app.state.grafo.fechar()


app = FastAPI(title="Rastro", lifespan=_ciclo)


@app.get("/saude")
def saude(response: Response) -> dict:
    if not _configurado():
        response.status_code = 503
        return {"ok": False, "neo4j": "NEO4J_URI não definido"}
    try:
        driver = app.state.grafo.driver()
        faltando = esquema.faltando(driver)
    except Exception as erro:
        app.state.grafo.fechar()
        response.status_code = 503
        return {"ok": False, "neo4j": f"fora do ar ({type(erro).__name__})"}
    if faltando:
        response.status_code = 503
    return {"ok": not faltando, "neo4j": "no ar", "esquema_faltando": faltando}
