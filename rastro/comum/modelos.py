"""Formatos combinados entre os blocos (ESCOPO.md, Parte 2, "Os formatos").

Só campos, sem lógica. Mudou algum campo? Avise o time antes do push:
P1, P2, P3 e P4 dependem deste arquivo.
"""

from typing import Literal

from pydantic import BaseModel, Field


# ---------- Lado da polícia: dados/bos.jsonl ----------

class Anexo(BaseModel):
    tipo: Literal["comprovante_pix", "conversa"]
    texto: str  # transcrição do print


class BO(BaseModel):
    id: str  # "BO-0001"
    delegacia: str
    registrado_em: str  # "2026-10-14"
    texto: str  # narrativa livre da vítima
    anexos: list[Anexo] = Field(default_factory=list)


# ---------- Lado do banco: dados/contestacoes.jsonl e dados/contas.jsonl ----------

class Contestacao(BaseModel):
    id: str  # "MED-0001"
    protocolo: str
    aberta_em: str  # "2026-10-14T19:40"
    e2e: str
    valor: float
    pago_em: str  # "2026-10-14T19:02"
    conta_recebedora: str  # conta_id, ex. "AUR-0001-0045123-9"
    chave_pix: str | None = None
    texto: str  # relato da vítima ao banco
    # Opcionais, inspirados no MED 2.0 (Guia MED v4.4 do BCB):
    recuperacao_id: str | None = None  # FundsRecoveryId, ex. "RV-2026-000045"
    situacao_tipo: Literal[
        "scam", "fraudulent_access", "account_takeover", "coercion"
    ] | None = None  # SituationType do DICT
    status: Literal["em_analise", "aprovada", "rejeitada", "cancelada"] | None = None


class Conta(BaseModel):
    conta_id: str  # "<banco>-<agência 4>-<conta 7>-<dígito>"
    banco: str
    aberta_em: str
    titular_nome: str
    titular_cpf_mascarado: str  # "***.123.456-**"
    chaves_pix: list[str] = Field(default_factory=list)
    pagadores_distintos_30d: int
    repasse_mediano_min: float
    saldo_atual: float
    # Opcionais: estatísticas que o DICT entrega aos bancos (Guia MED v4.4, 4.3.2)
    notificacoes_recebidas: int = Field(default=0, ge=0)
    marcacoes_fraude: int = Field(default=0, ge=0)


# ---------- Zona vermelha: dados/extratos.jsonl (só o cofre lê) ----------

class Lancamento(BaseModel):
    em: str
    tipo: Literal["entrada", "saida"]
    valor: float
    contraparte: str  # conta_id ou "pagador"
    e2e: str | None = None


class Extrato(BaseModel):
    conta_id: str
    lancamentos: list[Lancamento]


# ---------- Gabarito: dados/gabarito.json (SÓ o placar lê) ----------

TipoArmadilha = Literal[
    "homonimo",
    "chave_digitada_errada",
    "vizinho_1_digito",
    "mesmo_roteiro",
    "texto_escrivao",
    "dado_da_vitima",
    "dado_generico",
    "comerciante_honesto",
]


class RedeGabarito(BaseModel):
    rede_id: str  # "R-1"
    itens: list[str]  # ids de BOs e contestações
    contas: list[str]


class Armadilha(BaseModel):
    tipo: TipoArmadilha
    itens: list[str]
    nao_pode_juntar: bool
    nota: str = ""


class Gabarito(BaseModel):
    redes: list[RedeGabarito]
    soltos: list[str]
    armadilhas: list[Armadilha]


# ---------- Saída do leitor (IA): o que volta de cada BO ou contestação ----------

Campo = Literal[
    "chave_pix",
    "conta",
    "nome",
    "cpf_mascarado",
    "banco",
    "valor",
    "data_hora",
    "telefone",
    "e2e",
    "frase_golpista",
]


class Dado(BaseModel):
    campo: Campo
    valor_original: str
    papel: Literal["golpista", "vitima", "instituicao"]
    trecho: str  # cópia literal do pedaço da fonte
    fonte: Literal["texto", "comprovante_pix", "conversa", "contestacao"]


class Leitura(BaseModel):
    dados: list[Dado]


# ---------- Saída de cada sistema para o placar: saidas/grupos_<sistema>.json ----------

class Ligacao(BaseModel):
    a: str
    b: str
    tipo: Literal["certa", "provavel", "jeito"]
    motivo: str
    trechos: list[str] = Field(default_factory=list)


class Grupo(BaseModel):
    grupo_id: str
    itens: list[str]
    contas: list[str] = Field(default_factory=list)
    ligacoes: list[Ligacao] = Field(default_factory=list)


class SaidaGrupos(BaseModel):
    sistema: Literal["busca_exata", "policia", "banco", "cruzado"]
    grupos: list[Grupo]
