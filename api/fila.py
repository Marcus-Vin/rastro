"""A fila de trabalhos: cada lote enviado vira um (:Trabalho) e é lido em segundo plano.

    (:Trabalho {id, tipo, estado, bos, total, feitos, falhas, redes, motivo, criado_em, atualizado_em})

O estado vai de `pendente` a `em_andamento` e termina em `concluido` ou `erro`.
O plano grátis do Render não tem worker, então quem lê é uma thread da própria
API. `feitos` só anda depois que as leituras do bloco estão gravadas: se a API
cair no meio, o trabalho fica `em_andamento` e, na volta, continua de `feitos`.
Só há uma thread por processo; com mais de uma instância da API, dois processos
poderiam pegar o mesmo trabalho.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable

from rastro.policia import __main__ as esteira
from rastro.policia import grafo

if TYPE_CHECKING:
    from neo4j import Driver

log = logging.getLogger("rastro.api.fila")

TIPO = "ler_bos"
PENDENTE, EM_ANDAMENTO, CONCLUIDO, ERRO = "pendente", "em_andamento", "concluido", "erro"
_CAMPOS = ("id", "tipo", "estado", "bos", "total", "feitos", "falhas", "redes", "motivo", "criado_em", "atualizado_em")
_RETORNO = "RETURN " + ", ".join(f"t.{campo} AS {campo}" for campo in _CAMPOS)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def criar_na_transacao(tx, bos: list[str]) -> dict:
    """Cria `(:Trabalho)` dentro de uma transação aberta."""
    agora = _agora()
    registro = tx.run(
        "CREATE (t:Trabalho {id: $id, tipo: $tipo, estado: $estado, bos: $bos, total: size($bos), feitos: 0, "
        "falhas: [], criado_em: $agora, atualizado_em: $agora}) " + _RETORNO,
        id=uuid.uuid4().hex, tipo=TIPO, estado=PENDENTE, bos=bos, agora=agora,
    ).single()
    return dict(registro)


def criar(driver: Driver, bos: list[str]) -> dict:
    """Põe na fila a leitura destes BOs, que já têm de estar no grafo."""
    with driver.session() as sessao:
        return sessao.execute_write(criar_na_transacao, bos)


def ler(driver: Driver, trabalho_id: str) -> dict | None:
    registros = driver.execute_query("MATCH (t:Trabalho {id: $id}) " + _RETORNO, id=trabalho_id).records
    return dict(registros[0]) if registros else None


def listar(driver: Driver, limite: int = 50) -> list[dict]:
    registros = driver.execute_query(
        "MATCH (t:Trabalho) " + _RETORNO + " ORDER BY criado_em DESC LIMIT $limite", limite=limite
    ).records
    return [dict(registro) for registro in registros]


def _pegar_proximo(driver: Driver) -> dict | None:
    """O trabalho interrompido vem antes do pendente; dentro de cada um, o mais antigo."""
    registros = driver.execute_query(
        "MATCH (t:Trabalho {tipo: $tipo}) WHERE t.estado IN [$em_andamento, $pendente] "
        "WITH t ORDER BY CASE t.estado WHEN $em_andamento THEN 0 ELSE 1 END, t.criado_em LIMIT 1 "
        "SET t.estado = $em_andamento, t.atualizado_em = $agora " + _RETORNO,
        tipo=TIPO, em_andamento=EM_ANDAMENTO, pendente=PENDENTE, agora=_agora(),
    ).records
    return dict(registros[0]) if registros else None


def _bos_do_grafo(driver: Driver, ids: list[str]) -> dict[str, dict]:
    linhas = driver.execute_query(
        "MATCH (b:BO) WHERE b.id IN $ids AND b.texto IS NOT NULL "
        "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em, b.texto AS texto, "
        "coalesce(b.anexos_tipos, []) AS tipos, coalesce(b.anexos_textos, []) AS textos, "
        "b.leitura IS NOT NULL AS lido",
        ids=ids,
    ).records
    return {l["id"]: {"id": l["id"], "delegacia": l["delegacia"], "registrado_em": l["registrado_em"],
                      "texto": l["texto"],
                      "anexos": [{"tipo": tipo, "texto": texto} for tipo, texto in zip(l["tipos"], l["textos"])],
                      "lido": l["lido"]}
            for l in linhas}


def _avancar(driver: Driver, trabalho_id: str, feitos: int, falhas: list[str]) -> None:
    driver.execute_query(
        "MATCH (t:Trabalho {id: $id}) SET t.feitos = $feitos, t.falhas = t.falhas + $falhas, t.atualizado_em = $agora",
        id=trabalho_id, feitos=feitos, falhas=falhas, agora=_agora(),
    )


def _terminar(driver: Driver, trabalho_id: str, estado: str, **campos) -> None:
    driver.execute_query(
        "MATCH (t:Trabalho {id: $id}) SET t.estado = $estado, t.atualizado_em = $agora, t += $campos",
        id=trabalho_id, estado=estado, agora=_agora(), campos=campos,
    )


def processar(driver: Driver, trabalho: dict, bloco: int = esteira.MAX_WORKERS,
              parar: threading.Event | None = None) -> None:
    """Lê os BOs que faltam, de `bloco` em `bloco`, e no fim monta as redes com todas as leituras do grafo.

    BO que já tem leitura conta como feito sem ser lido de novo (no modo ao vivo, ler custa).
    Um erro do banco, ou `parar` entre um bloco e outro, deixa o trabalho `em_andamento`
    para a próxima volta da fila.
    """
    feitos = trabalho["feitos"]
    ids = trabalho["bos"]
    while feitos < len(ids):
        if parar is not None and parar.is_set():
            return
        parte = ids[feitos:feitos + bloco]
        no_grafo = _bos_do_grafo(driver, parte)
        falhas = [f"{bo_id}: não está no grafo" for bo_id in parte if bo_id not in no_grafo]
        para_ler = [no_grafo[bo_id] for bo_id in parte if bo_id in no_grafo and not no_grafo[bo_id]["lido"]]
        if para_ler:
            itens, sem_cache, outras = esteira.ler_todos(para_ler, min(bloco, esteira.MAX_WORKERS))
            if itens:
                grafo.gravar_leituras(driver, itens)
            falhas += [f"{bo_id}: sem resposta gravada: {motivo}" for bo_id, motivo in sem_cache]
            falhas += [f"{bo_id}: {motivo}" for bo_id, motivo in outras]
        feitos += len(parte)
        _avancar(driver, trabalho["id"], feitos, falhas)
    if parar is not None and parar.is_set():
        return

    leituras = grafo.ler_leituras(driver)
    if not leituras:
        _terminar(driver, trabalho["id"], ERRO, motivo="nenhum BO do grafo tem leitura", redes=0)
        return
    montagem = esteira._funcao("montar_redes", "redes.py")(leituras, driver=driver)
    from api import casos

    casos.avisar_bos_novos(driver)
    _terminar(driver, trabalho["id"], CONCLUIDO, redes=len(montagem["grupos"]["grupos"]))


def processar_proximo(driver: Driver, parar: threading.Event | None = None) -> bool:
    """Processa um trabalho da fila. Devolve False se a fila está vazia."""
    trabalho = _pegar_proximo(driver)
    if trabalho is None:
        return False
    try:
        processar(driver, trabalho, parar=parar)
    except Exception as erro:
        # sem banco, o trabalho fica em_andamento e volta na próxima rodada
        if _banco_caiu(erro):
            raise
        log.exception("trabalho %s falhou", trabalho["id"])
        _terminar(driver, trabalho["id"], ERRO, motivo=f"{type(erro).__name__}: {erro}")
    return True


def _banco_caiu(erro: Exception) -> bool:
    from neo4j.exceptions import DriverError, ServiceUnavailable, SessionExpired, TransientError

    return isinstance(erro, (ServiceUnavailable, SessionExpired, TransientError, DriverError, OSError))


class Fila:
    """A thread que esvazia a fila. Acorda com `avisar()` ou a cada `intervalo` segundos."""

    def __init__(self, abrir_driver: Callable[[], Driver], intervalo: float = 5.0) -> None:
        self._abrir_driver = abrir_driver
        self._intervalo = intervalo
        self._acordar = threading.Event()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._rodar, name="rastro-fila", daemon=True)
        self._thread.start()

    def avisar(self) -> None:
        self._acordar.set()

    def parar(self, espera: float = 10.0) -> None:
        self._parar.set()
        self._acordar.set()
        if self._thread is not None:
            self._thread.join(espera)

    def _rodar(self) -> None:
        while not self._parar.is_set():
            try:
                driver = self._abrir_driver()
                while not self._parar.is_set() and processar_proximo(driver, self._parar):
                    pass
            except Exception as erro:
                log.warning("fila parada até a próxima volta (%s)", type(erro).__name__)
            self._acordar.wait(self._intervalo)
            self._acordar.clear()
