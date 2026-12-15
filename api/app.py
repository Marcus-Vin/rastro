"""A API do Rastro: a conexão com o Neo4j, o esquema, a rota de saúde, as rotas de leitura e a fila."""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Response, status

from api import esquema, fila
from api.rotas import rotas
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


def _driver_ou_503():
    if not _configurado():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "NEO4J_URI não definido")
    try:
        return app.state.grafo.driver()
    except Exception as erro:
        app.state.grafo.fechar()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Neo4j fora do ar ({type(erro).__name__})") from erro


def _avisar_fila() -> None:
    if app.state.fila is not None:
        app.state.fila.avisar()


@asynccontextmanager
async def _ciclo(app: FastAPI):
    app.state.grafo = Grafo()
    app.state.driver = _driver_ou_503
    app.state.avisar_fila = _avisar_fila
    app.state.fila = None
    if _configurado():
        try:
            app.state.grafo.driver()
        except Exception as erro:
            # a API sobe mesmo com o banco fora; a saúde mostra o problema
            log.warning("Neo4j fora do ar na subida (%s)", type(erro).__name__)
        # na subida, a fila retoma o trabalho que ficou em_andamento
        app.state.fila = fila.Fila(app.state.grafo.driver)
        app.state.fila.iniciar()
    yield
    if app.state.fila is not None:
        app.state.fila.parar()
    app.state.grafo.fechar()


app = FastAPI(title="Rastro", lifespan=_ciclo)
app.include_router(rotas)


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
