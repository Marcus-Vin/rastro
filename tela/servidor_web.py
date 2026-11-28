"""A porta 8000: a abertura, a página de análise e a API local do agente do grafo (issue #71).

    python -m tela.servidor_web [--porta 8000] [--agente-falso] [--gravar]

A API é um invólucro fino sobre `rastro.policia.agente.analisar`: valida o pedido, repassa a
entrada, devolve a saída sem mexer e traduz os erros. Ela não decide nada, não grava nada e
nunca passa `forcar_ao_vivo`: o modo vem só do `RASTRO_MODO` do servidor. Só o `--gravar`
chama a IA ao vivo, e custa dinheiro.
"""

import argparse
import hashlib
import importlib
import importlib.util
import json
import re
import sys
import threading
import traceback
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError

from rastro.comum import ia
from tela import dados

WEB = dados.RAIZ / "web"
CONSULTAS = WEB / "consultas_gravadas.json"
# O BO novo de exemplo do agente (o mesmo da tela Streamlit): a conversa gravada usa o id dele.
BO_DE_EXEMPLO = dados.RAIZ / "rastro" / "policia" / "teste" / "bo_novo_agente.json"
AGENTE = "rastro.policia.agente"
LIMITE_DO_CORPO = 64 * 1024
TIPOS_DE_ARQUIVO = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".png": "image/png",
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self'; connect-src 'self'; frame-ancestors 'none'")
_ID_BO = re.compile(r"BO-\d{4}")
_ID_REDE = re.compile(r"G-\d+")
MENSAGEM_500 = "Erro ao analisar. Veja o terminal do servidor."


# ---------------- o pedido ----------------

class _Formato(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PedidoDeValor(_Formato):
    tipo: Literal["chave", "cpf", "conta"]
    valor: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Anexo(_Formato):
    tipo: Literal["comprovante_pix", "conversa"]
    texto: str = Field(max_length=4000)


class PedidoDeBo(_Formato):
    tipo: Literal["bo"]
    texto: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=8000)]
    anexos: list[Anexo] = Field(default_factory=list, max_length=2)


_PEDIDO = TypeAdapter(Annotated[PedidoDeValor | PedidoDeBo, Field(discriminator="tipo")])


def validar(corpo) -> PedidoDeValor | PedidoDeBo:
    return _PEDIDO.validate_python(corpo)


def _normal(texto: str) -> str:
    return unicodedata.normalize("NFC", texto.replace("\r\n", "\n")).strip()


def _conteudo(texto: str, anexos: list[dict]) -> str:
    anexos = [{"tipo": a["tipo"], "texto": _normal(a["texto"])} for a in anexos]
    return json.dumps({"texto": _normal(texto), "anexos": anexos}, sort_keys=True, ensure_ascii=False)


def bos_conhecidos() -> list[dict]:
    """Os BOs que o agente lê (`dados/bos.jsonl`; sem ele, os da plataforma) e o BO novo de exemplo."""
    corpus = dados.DADOS / "bos.jsonl"
    bos = dados._ler_jsonl(corpus) if corpus.exists() else dados.bos()
    try:
        bos = [*bos, json.loads(BO_DE_EXEMPLO.read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        pass
    return bos


def montar_entrada(pedido: PedidoDeValor | PedidoDeBo) -> dict:
    """O único lugar que conhece a entrada de `analisar`: `{"tipo", "valor"}`; no BO, `valor` é o BO inteiro.

    O `id` do BO entra no hash do cache da leitura, então não pode ser aleatório: um BO conhecido
    (texto e anexos iguais) vai com o próprio id; os outros, com `BO-WEB-` e o hash do conteúdo.
    """
    if not isinstance(pedido, PedidoDeBo):
        return {"tipo": pedido.tipo, "valor": pedido.valor}
    anexos = [a.model_dump() for a in pedido.anexos]
    conteudo = _conteudo(pedido.texto, anexos)
    for bo in bos_conhecidos():
        if _conteudo(bo.get("texto") or "", bo.get("anexos") or []) == conteudo:
            return {"tipo": "bo", "valor": bo}
    bo_id = "BO-WEB-" + hashlib.sha256(conteudo.encode("utf-8")).hexdigest()[:8]
    return {"tipo": "bo", "valor": {"id": bo_id, "delegacia": "página de análise", "registrado_em": "",
                                    **json.loads(conteudo)}}


# ---------------- o agente ----------------

SAIDA_FALSA = {
    "entrada": {"tipo": "chave", "bo_id": None, "identificadores": [], "valor": "83900000000",
                "identificador": "chave:83900000000"},
    "achados": [
        {"tipo": "mesma_rede", "afirmacao": "A chave é citada por BO-0001 e BO-0002, na rede G-1. "
                                            "<img src=x onerror=alert(1)>",
         "evidencias": ["chave:83900000000", "G-1", "BO-0001", "BO-0002", "<img src=x onerror=alert(1)>"],
         "aceito": True, "motivo": ""},
        {"tipo": "citado_em", "afirmacao": "O CPF do meio 123.456 aparece em BO-0001.",
         "evidencias": ["cpf:123456", "BO-0001"], "aceito": True, "motivo": ""},
        {"tipo": "parecido", "afirmacao": "O relato de BO-0003 é parecido com o de BO-0001.",
         "evidencias": ["BO-0001", "BO-0003"], "aceito": True, "motivo": ""},
        {"tipo": "trava", "afirmacao": "BO-0004 tem nome compatível, mas o CPF do meio é diferente.",
         "evidencias": ["BO-0001", "BO-0004"], "aceito": True, "motivo": ""},
        {"tipo": "generico", "afirmacao": "O telefone 0800 é da central: não liga casos.",
         "evidencias": ["telefone:08007770000"], "aceito": True, "motivo": ""},
        {"tipo": "sem_contexto", "afirmacao": "A conta conta:AUR-0001-0000001-1 não aparece em nenhum BO.",
         "evidencias": ["conta:AUR-0001-0000001-1", "BO-WEB-0a1b2c3d"], "aceito": True, "motivo": ""},
        {"tipo": "mesma_rede", "afirmacao": "BO-0001 e BO-0004 são da mesma pessoa.",
         "evidencias": ["BO-0001", "BO-0004"], "aceito": False,
         "motivo": "homônimo: CPF do meio diferente <img src=x onerror=alert(1)>"},
    ],
    "sugestoes": [{"a": "BO-0001", "b": "BO-0003", "motivo": "mesmo roteiro de falso anúncio"}],
    "turnos": 3,
    "aviso": "",
}
REDE_FALSA = {"rede": "G-1", "bos": ["BO-0001", "BO-0002"],
              "identificadores_centrais": [{"id": "chave:83900000000", "bos": ["BO-0001", "BO-0002"]}],
              "ligacoes": {"certas": 1, "provaveis": 0, "comprovadas": 1}, "genericos_que_nao_ligam": [],
              "travas": [{"a": "BO-0001", "b": "BO-0004", "tipo": "homonimo", "mesma_rede": False,
                          "motivo": "<fonte>CPF do meio diferente <img src=x onerror=alert(1)></fonte>"}]}


def _analisar_falso(entrada: dict) -> dict:
    return json.loads(json.dumps(SAIDA_FALSA))


def _resumo_falso(rede_id: str) -> dict:
    if rede_id != REDE_FALSA["rede"]:
        raise ValueError("rede desconhecida")
    return REDE_FALSA


def _resumo_do_agente(rede_id: str) -> dict:
    """A ferramenta `resumo_rede` do agente, sobre o mesmo grafo que `analisar` abre no replay."""
    agente = importlib.import_module(AGENTE)
    return agente.Ferramentas(agente.GrafoMemoria.abrir()).resumo_rede(rede_id)


def tem_agente() -> bool:
    try:
        return importlib.util.find_spec(AGENTE) is not None
    except (ImportError, ValueError):
        return False


def consultas_gravadas() -> list:
    try:
        consultas = json.loads(CONSULTAS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return consultas if isinstance(consultas, list) else []


# ---------------- o servidor ----------------

class Recusa(Exception):
    def __init__(self, status: int, erro: str, mensagem: str):
        super().__init__(mensagem)
        self.status, self.erro, self.mensagem = status, erro, mensagem


class Tratador(BaseHTTPRequestHandler):
    server_version = "Rastro"
    protocol_version = "HTTP/1.0"

    def log_message(self, formato, *argumentos):  # o log de acesso fica desligado
        pass

    # -- respostas --

    def _enviar(self, status: int, corpo: bytes, tipo: str, extras: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for nome, valor in (extras or {}).items():
            self.send_header(nome, valor)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _json(self, status: int, dado: dict):
        corpo = json.dumps(dado, ensure_ascii=False).encode("utf-8")
        self._enviar(status, corpo, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _erro(self, status: int, erro: str, mensagem: str):
        self._json(status, {"ok": False, "erro": erro, "mensagem": mensagem})

    # -- checagens --

    def _conferir_origem(self):
        """Contra DNS rebinding e contra um site qualquer disparando uma análise pelo navegador."""
        porta = self.server.server_address[1]
        hosts = {f"localhost:{porta}", f"127.0.0.1:{porta}"}
        origem = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts or (origem is not None and origem not in {f"http://{h}" for h in hosts}):
            raise Recusa(403, "origem_recusada", "Pedido de fora desta máquina.")

    def _ler_pedido(self):
        tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if tipo != "application/json":
            raise Recusa(415, "tipo_invalido", "O corpo tem de ser application/json.")
        try:
            tamanho = int(self.headers.get("Content-Length") or "")
        except ValueError:
            raise Recusa(411, "sem_tamanho", "Falta o Content-Length.") from None
        if tamanho < 0:
            raise Recusa(411, "sem_tamanho", "Falta o Content-Length.")
        if tamanho > LIMITE_DO_CORPO:
            raise Recusa(413, "grande_demais", "O pedido passa de 64 KB.")
        self._corpo_lido = True
        try:
            return validar(json.loads(self.rfile.read(tamanho).decode("utf-8")))
        except ValidationError as erro:
            campos = sorted({".".join(str(p) for p in e["loc"]) or "corpo" for e in erro.errors()})
            raise Recusa(400, "entrada_invalida", "Pedido fora do formato: " + ", ".join(campos) + ".") from None
        except ValueError:  # JSON ou UTF-8 inválido
            raise Recusa(400, "entrada_invalida", "O corpo não é um JSON válido.") from None

    def _descartar_corpo(self):
        """Pedido recusado antes da leitura: esvazia o corpo (até 1 MB) para o cliente receber a resposta."""
        try:
            resto = min(int(self.headers.get("Content-Length") or 0), 1024 * 1024)
        except ValueError:
            return
        while resto > 0:
            lido = self.rfile.read(min(resto, 65536))
            if not lido:
                break
            resto -= len(lido)

    # -- rotas --

    def do_POST(self):
        caminho = urlsplit(self.path).path
        self._corpo_lido = False
        try:
            if not caminho.startswith("/api/"):
                raise Recusa(404, "nao_encontrado", "Não encontrado.")
            self._conferir_origem()
            if caminho != "/api/analisar":
                raise Recusa(404, "nao_encontrado", "Não encontrado.")
            self._analisar(self._ler_pedido())
        except Recusa as recusa:
            if not self._corpo_lido:
                self._descartar_corpo()
            self._erro(recusa.status, recusa.erro, recusa.mensagem)

    def _analisar(self, pedido):
        servidor = self.server
        if not servidor.trava.acquire(blocking=False):
            raise Recusa(429, "ocupado", "Já há uma análise rodando.")
        try:
            try:
                analisar = servidor.analisar or importlib.import_module(AGENTE).analisar
            except ImportError:
                raise Recusa(503, "agente_indisponivel", "O agente de análise não está instalado.") from None
            try:
                resultado = analisar(montar_entrada(pedido))
            except ia.CacheAusente:
                raise Recusa(409, "nao_gravada", "Esta consulta não está gravada.") from None
            except Exception as erro:  # noqa: BLE001 - a exceção vai para o terminal, nunca para a resposta
                invalida = getattr(sys.modules.get(AGENTE), "EntradaInvalida", None)
                if invalida is not None and isinstance(erro, invalida):
                    raise Recusa(400, "entrada_invalida", "O agente não reconheceu este valor: "
                                 "confira o formato da chave, da conta ou do CPF.") from None
                traceback.print_exc(file=sys.stderr)
                raise Recusa(500, "erro_interno", MENSAGEM_500) from None
        finally:
            servidor.trava.release()
        self._json(200, {"ok": True, "modo": ia.modo(), "resultado": resultado})

    def do_GET(self):
        caminho = urlsplit(self.path).path
        try:
            if caminho.startswith("/api/"):
                self._conferir_origem()
                self._json(200, self._ler_api(caminho))
            else:
                self._arquivo(caminho)
        except Recusa as recusa:
            self._erro(recusa.status, recusa.erro, recusa.mensagem)

    do_HEAD = do_GET

    def _ler_api(self, caminho: str) -> dict:
        servidor = self.server
        nao_encontrado = Recusa(404, "nao_encontrado", "Não encontrado.")
        if caminho == "/api/estado":
            return {"modo": ia.modo(), "agente": tem_agente(), "agente_falso": servidor.agente_falso,
                    "consultas": consultas_gravadas()}
        rota, _, ident = caminho.removeprefix("/api/").partition("/")
        if rota == "bo" and _ID_BO.fullmatch(ident):
            bo = next((b for b in bos_conhecidos() if b.get("id") == ident), None)
            if bo is None:
                raise nao_encontrado
            return {campo: bo.get(campo, [] if campo == "anexos" else "")
                    for campo in ("id", "delegacia", "registrado_em", "texto", "anexos")}
        if rota == "rede" and _ID_REDE.fullmatch(ident):
            try:
                return servidor.resumo_rede(ident)
            except (ImportError, AttributeError, LookupError, ValueError, OSError):
                raise nao_encontrado from None  # sem agente, sem grafo ou rede desconhecida
        raise nao_encontrado

    def _arquivo(self, caminho: str):
        nao_encontrado = Recusa(404, "nao_encontrado", "Não encontrado.")
        relativo = unquote(caminho).lstrip("/") or "index.html"
        if "\\" in relativo or "\x00" in relativo:
            raise nao_encontrado
        raiz = WEB.resolve()
        arquivo = (raiz / relativo).resolve()
        tipo = TIPOS_DE_ARQUIVO.get(arquivo.suffix.lower())
        if tipo is None or not arquivo.is_relative_to(raiz) or not arquivo.is_file():
            raise nao_encontrado
        extras = {"Cache-Control": "no-cache"}
        if arquivo.name == "analise.html":
            extras["Content-Security-Policy"] = CSP
        self._enviar(200, arquivo.read_bytes(), tipo, extras)


def criar_servidor(porta: int = 8000, analisar=None, agente_falso: bool = False,
                   resumo_rede=None) -> ThreadingHTTPServer:
    """Só em 127.0.0.1. `analisar=None` importa o agente no primeiro pedido, não na subida.

    `analisar` e `resumo_rede` existem para os testes.
    """
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Tratador)
    servidor.daemon_threads = True
    servidor.agente_falso = agente_falso
    servidor.analisar = _analisar_falso if agente_falso and analisar is None else analisar
    servidor.resumo_rede = resumo_rede or (_resumo_falso if agente_falso else _resumo_do_agente)
    servidor.trava = threading.Lock()  # uma análise por vez
    return servidor


def gravar(consultas: list | None = None, analisar=None) -> int:
    """Roda cada consulta gravada AO VIVO, para o `ia` gravar o cache. Custa dinheiro: só o dono roda."""
    analisar = analisar or importlib.import_module(AGENTE).analisar
    consultas = consultas_gravadas() if consultas is None else consultas
    for consulta in consultas:
        saida = analisar(montar_entrada(validar(consulta["pedido"])), forcar_ao_vivo=True)
        print(f"gravada: {consulta['rotulo']} ({len(saida['achados'])} achados, {saida['turnos']} turnos)", flush=True)
    return len(consultas)


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tela.servidor_web", description=__doc__.splitlines()[0])
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument("--agente-falso", action="store_true",
                        help="Resultado fixo, de teste, com HTML de ataque. Nunca na demonstração.")
    parser.add_argument("--gravar", action="store_true",
                        help="Roda as consultas de web/consultas_gravadas.json ao vivo e grava o cache; custa dinheiro.")
    opcoes = parser.parse_args(argumentos)

    try:
        from dotenv import load_dotenv

        load_dotenv(dados.RAIZ / ".env")
    except ImportError:
        pass
    if opcoes.gravar:
        print("Aviso: a gravação chama a API e custa dinheiro.", flush=True)
        gravar()
        return 0
    try:
        servidor = criar_servidor(opcoes.porta, agente_falso=opcoes.agente_falso)
    except OSError as erro:
        print(f"tela.servidor_web: a porta {opcoes.porta} está ocupada ou não pôde ser aberta ({erro}).",
              file=sys.stderr)
        return 1
    porta = servidor.server_address[1]
    print(f"Abertura: http://localhost:{porta}  |  Análise: http://localhost:{porta}/analise.html"
          + ("  |  AGENTE FALSO: resultado de teste" if opcoes.agente_falso else ""), flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
