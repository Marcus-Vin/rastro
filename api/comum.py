"""Utilitários compartilhados entre os módulos da API."""

from __future__ import annotations

from datetime import datetime, timezone

_CAMPOS_BO_RESUMO = "b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em"
_CAMPOS_BO_COMPLETO = (
    _CAMPOS_BO_RESUMO
    + ", b.texto AS texto, coalesce(b.anexos_textos, []) AS anexos_textos, b.leitura AS leitura"
)


def agora_iso(*, milissegundos: bool = False) -> str:
    """Timestamp UTC ISO-8601 (precisão de segundos por padrão ou milissegundos)."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds" if milissegundos else "seconds")


def driver_da_requisicao(request):
    return request.app.state.driver()


def autor_efetivo(usuario: dict | None, fallback: str) -> str:
    return usuario["email"] if usuario is not None else fallback


def exigir_caso(request, caso_id: str, *, escrita: bool = False, gestao: bool = False):
    from api import auth
    driver = driver_da_requisicao(request)
    usuario = auth.exigir_usuario(request, driver)
    auth.exigir_acesso_caso(driver, caso_id, usuario, escrita=escrita, gestao=gestao)
    return driver, usuario


def bos_do_caso(
    executor,
    caso_id: str,
    *,
    rede_id: str | None = None,
    origem_tipo: str | None = None,
    incluir_texto: bool = False,
) -> list[dict]:
    """Retorna os BOs não-sigilosos ligados a um caso (via rede, BO direto ou identificador).

    Aceita tanto uma `Session`/`Transaction` (`executor.run(...)`).
    """
    campos = _CAMPOS_BO_COMPLETO if incluir_texto else _CAMPOS_BO_RESUMO
    if rede_id:
        return [
            dict(r) for r in executor.run(
                f"MATCH (b:BO)-[:EM]->(r:Rede {{id: $rede}}) WHERE NOT b:Sigiloso "
                f"RETURN {campos} ORDER BY b.id",
                rede=rede_id,
            )
        ]

    if origem_tipo in (None, "bo"):
        bos = [
            dict(r) for r in executor.run(
                f"MATCH (c:Caso {{id: $id}})-[:INVESTIGA]->(b:BO) WHERE NOT b:Sigiloso "
                f"RETURN {campos} ORDER BY b.id",
                id=caso_id,
            )
        ]
        if bos or origem_tipo == "bo":
            return bos

    return [
        dict(r) for r in executor.run(
            f"MATCH (c:Caso {{id: $id}})-[:INVESTIGA]->(i:Identificador)<-[:CITA]-(b:BO) "
            f"WHERE NOT b:Sigiloso "
            f"RETURN DISTINCT {campos} ORDER BY b.id",
            id=caso_id,
        )
    ]
