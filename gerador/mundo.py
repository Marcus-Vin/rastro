"""Monta o mundo verdadeiro do corpus (issue #1): redes, contas, vítimas, pagamentos e E2E.

Rodar: python -m gerador.mundo

Saídas:
- gerador/saida/mundo.json: o mundo inteiro (só para o P1);
- gerador/saida/contestacoes_sem_texto.jsonl: os campos estruturados das contestações;
- gerador/fichas/<id>.json: uma ficha por BO e por contestação, com as formas escritas obrigatórias;
- dados/contas.jsonl, dados/extratos.jsonl, dados/gabarito.json, dados/lote_novo.json e dados/coaf_comunicacoes.jsonl.

Os textos (dados/bos.jsonl e dados/contestacoes.jsonl) saem do gerador/montar.py.
"""

import json
import random
import shutil
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path

from rapidfuzz.distance import DamerauLevenshtein

from rastro.comum.bancos import BANCOS

SEMENTE = 20261128
DATA_REFERENCIA = date(2026, 11, 28)
INICIO, FIM = datetime(2026, 9, 1), datetime(2026, 11, 27, 23, 59)

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "dados"
GERADOR = RAIZ / "gerador"
SAIDA = GERADOR / "saida"
FICHAS = GERADOR / "fichas"

COD_BANCOS = ["AUR", "LIT", "SER"]
SAC_0800 = {"AUR": "0800 701 1100", "LIT": "0800 721 0000", "SER": "0800 733 2200"}
CENTRAL_FEIRAJA = "(11) 3090-4412"
ESCRIVAO = ("A vítima foi orientada quanto aos procedimentos junto à instituição financeira "
            "e quanto à guarda dos comprovantes.")
ALNUM = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
# Só domínios reservados (RFC 2606), para nenhum e-mail real entrar no corpus.
DOMINIOS_EMAIL = ["mail.example", "correio.example", "caixapostal.example"]

PRIMEIROS_F = ["Ana", "Beatriz", "Camila", "Daniela", "Eliane", "Fabiana", "Gabriela", "Helena", "Isabela", "Joana",
               "Karina", "Larissa", "Mariana", "Natália", "Patrícia", "Renata", "Simone", "Tatiane", "Vanessa", "Yasmin",
               "Luciana", "Sandra", "Rosângela", "Cláudia", "Juliana", "Débora", "Fernanda", "Aline", "Priscila", "Adriana"]
PRIMEIROS_M = ["André", "Bruno", "Carlos", "Diego", "Eduardo", "Felipe", "Gustavo", "Henrique", "Igor", "Jorge",
               "Leonardo", "Mateus", "Nelson", "Otávio", "Paulo", "Rafael", "Sérgio", "Thiago", "Vinícius", "Wagner",
               "Antônio", "Francisco", "José", "Luiz", "Márcio", "Roberto", "Severino", "Edson", "Fábio", "Ricardo"]
SOBRENOMES = ["Silva", "Santos", "Oliveira", "Souza", "Pereira", "Costa", "Rodrigues", "Almeida", "Nascimento", "Araújo",
              "Melo", "Barbosa", "Ribeiro", "Cavalcanti", "Lima", "Gomes", "Carvalho", "Rocha", "Dias", "Moura",
              "Freitas", "Batista", "Medeiros", "Brito", "Farias", "Teixeira", "Correia", "Pinto", "Vieira", "Monteiro"]
DELEGACIAS = ["DP Mangabeira", "DP Bancários", "DP Cabedelo", "DP Bayeux", "DP Santa Rita", "DP Tambaú",
              "Central de Flagrantes", "DP Cristo Redentor", "DP Valentina", "DP Jaguaribe", "DP Torre",
              "Delegacia de Crimes Cibernéticos"]

ESTILOS = ["curto", "longo", "erros_digitacao", "giria", "minusculo", "hora_aproximada", "formal"]

# Kits de golpe: frases do golpista e a história de cada tipo.
KITS = {
    "anuncio_falso": {
        "frases": ["tenho mais 3 interessado, se mandar o sinal hj ela é sua", "manda o sinal que eu seguro pra vc",
                   "só consigo mostrar depois do sinal, to viajando", "preço baixo pq preciso vender rapido",
                   "faz o pix que amanhã cedo eu te entrego"],
        "produtos": [("moto 160 cilindradas 2019", 3500), ("moto 150 cilindradas 2018", 3200), ("celular top de linha", 1900),
                     ("notebook gamer", 2400), ("videogame com dois controles", 1500), ("bicicleta elétrica", 2100)],
    },
    "falsa_central": {
        "frases": ["detectamos uma compra suspeita no seu cartão", "precisamos transferir seu saldo para uma conta segura",
                   "não desligue, estou com o setor de fraudes na linha", "é um procedimento padrão de segurança"],
    },
    "falso_emprego": {
        "persona": "Juliana, do RH da Conecta Talentos",
        "frases": ["é só curtir e avaliar produtos, você ganha de 50 a 300 por dia",
                   "pra liberar o saque precisa pagar a taxa de ativação da conta",
                   "falta só a última tarefa premium pra liberar tudo", "todo mundo do grupo já sacou hoje"],
    },
    "falso_investimento": {
        "persona": "Rafael, assessor da Vértice Invest",
        "frases": ["rendimento garantido de 5% ao dia", "é o último lote do robô de investimento",
                   "pra sacar precisa pagar o imposto da operação antes", "quanto mais você coloca, mais o robô rende"],
    },
    "falso_parente": {
        "frases": ["oi mãe, troquei de número, salva esse", "to sem acesso ao banco, paga um boleto pra mim?",
                   "amanhã cedo eu te devolvo"],
    },
    "falso_aluguel": {
        "frases": ["a casa tem vista pro mar, só mais uma data livre", "faz a reserva hoje que eu bloqueio a data",
                   "metade agora e metade na entrega das chaves"],
    },
    "falso_ingresso": {
        "frases": ["os ingressos são originais, comprei e não vou poder ir", "mando o ingresso por email assim que cair o pix",
                   "tem outro rapaz querendo, preciso confirmar agora"],
    },
    "encomenda": {
        "frases": ["sua encomenda está retida, pague a taxa de liberação", "o prazo para pagamento vence hoje",
                   "após o pagamento a entrega é feita em 24 horas"],
    },
    "desacordo_comercial": {"frases": []},
}
FAIXA_VALOR = {"anuncio_falso": (600, 1000), "falsa_central": (1500, 5000), "falso_emprego": (80, 400),
               "falso_investimento": (500, 3000), "falso_parente": (300, 1500), "falso_aluguel": (400, 1200),
               "falso_ingresso": (200, 800), "encomenda": (40, 180), "desacordo_comercial": (60, 400)}
# Golpes em que o telefone da central do FeiraJá pode aparecer (anúncio no marketplace).
GOLPES_FEIRAJA = {"anuncio_falso", "falso_aluguel", "falso_ingresso"}

# (rede, golpe, nº de vítimas, (ambos, só BO, só contestação), nº de contas, janela)
REDES_MENORES = [
    ("R-2", "falsa_central", 20, 2, (datetime(2026, 9, 1), datetime(2026, 10, 20))),
    ("R-3", "falso_emprego", 20, 2, (datetime(2026, 9, 10), datetime(2026, 10, 15))),
    ("R-4", "falso_emprego", 18, 2, (datetime(2026, 10, 1), datetime(2026, 11, 10))),
    ("R-5", "falso_emprego", 18, 1, (datetime(2026, 10, 20), datetime(2026, 11, 25))),
    ("R-6", "falso_investimento", 20, 3, (datetime(2026, 9, 15), datetime(2026, 11, 20))),
]
GOLPES_SOLTOS = ["anuncio_falso"] * 18 + ["falso_parente"] * 14 + ["falso_aluguel"] * 16 + ["falso_ingresso"] * 14 + \
                ["falsa_central"] * 14 + ["encomenda"] * 12 + ["falso_investimento"] * 10
N_SOLTOS = 98
# Sobreposição do corpus inteiro (issue #1): 50% com BO e contestação, 30% só BO e 20% só contestação.
TOTAL_VITIMAS = 250


class Mundo:
    def __init__(self, semente: int = SEMENTE):
        self.r = random.Random(semente)
        self.contas: dict[str, dict] = {}
        self.vitimas: list[dict] = []
        self.redes: dict[str, dict] = {}
        self.chaves_usadas: set[str] = set()
        self.e2e_usados: set[str] = set()
        self.cpfs_usados: set[str] = set()
        self.extras_extrato: dict[str, list] = {}

    # ---------- utilitários ----------

    def nome(self, genero=None):
        genero = genero or self.r.choice("FM")
        primeiro = self.r.choice(PRIMEIROS_F if genero == "F" else PRIMEIROS_M)
        meio, ultimo = self.r.sample(SOBRENOMES, 2)
        return genero, f"{primeiro} {meio} {ultimo}"

    def cpf_mascarado(self):
        while True:
            m = f"***.{self.r.randint(100, 999)}.{self.r.randint(100, 999)}-**"
            if m not in self.cpfs_usados:
                self.cpfs_usados.add(m)
                return m

    def telefone(self, ddd=None):
        return f"{ddd or self.r.choice(['83', '83', '83', '81', '84'])}9{self.r.randint(81000000, 99999999)}"

    def chave_nova(self, tipo, nome=""):
        while True:
            if tipo == "telefone":
                k = self.telefone()
            elif tipo == "email":
                base = nome.lower().split()[0] if nome else "contato"
                base = base.translate(str.maketrans("áâãéêíóôõúç", "aaaeeiooouc"))
                sufixo = self.r.choice(["vendas", "ofertas", "pix", "loja", "negocios", "oficial", str(self.r.randint(10, 99))])
                k = f"{base}.{sufixo}{self.r.randint(1, 99)}@{self.r.choice(DOMINIOS_EMAIL)}"
            else:
                h = "".join(self.r.choice("0123456789abcdef") for _ in range(32))
                k = f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"
            # nenhuma chave nova pode ficar a 1 dígito de outra (só as armadilhas planejadas)
            if k not in self.chaves_usadas and all(
                    DamerauLevenshtein.distance(k, o) > 1 for o in self.chaves_usadas if abs(len(o) - len(k)) <= 1):
                self.chaves_usadas.add(k)
                return k

    def conta_id_novo(self, cod):
        while True:
            cid = f"{cod}-{self.r.randint(1, 30):04d}-{self.r.randint(10000, 999999):07d}-{self.r.randint(0, 9)}"
            if cid not in self.contas:
                return cid

    def e2e(self, pagador, quando: datetime):
        while True:
            e = "E" + BANCOS[pagador]["ispb"] + quando.strftime("%Y%m%d%H%M") + "".join(self.r.choice(ALNUM) for _ in range(11))
            if e not in self.e2e_usados:
                self.e2e_usados.add(e)
                return e

    def momento(self, ini: datetime, fim: datetime):
        seg = self.r.randint(0, int((fim - ini).total_seconds()))
        t = ini + timedelta(seconds=seg)
        # golpes acontecem mais de dia e à noite
        return t.replace(hour=self.r.choice([9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 20, 21, 22]),
                         second=0, microsecond=0)

    def nova_conta(self, cod, papel, rede, aberta_em: date, titular=None, cpf=None, chave_tipo=None, chave=None, cid=None):
        cid = cid or self.conta_id_novo(cod)
        if titular is None:
            _, titular = self.nome()
        titular = titular.upper().translate(str.maketrans("ÁÂÃÉÊÍÓÔÕÚÇ", "AAAEEIOOOUC"))
        if chave is None:
            chave = self.chave_nova(chave_tipo or self.r.choice(["telefone", "email", "aleatoria"]), titular)
        else:
            self.chaves_usadas.add(chave)
        self.contas[cid] = dict(conta_id=cid, banco=BANCOS[cod]["nome"], cod=cod, aberta_em=aberta_em.isoformat(),
                                titular_nome=titular, titular_cpf_mascarado=cpf or self.cpf_mascarado(),
                                chaves_pix=[chave], papel=papel, rede=rede)
        return cid

    # ---------- o mundo ----------

    def montar(self):
        self.montar_r1()
        for rede_id, golpe, n, n_contas, janela in REDES_MENORES:
            self.montar_rede_menor(rede_id, golpe, n, n_contas, janela)
        self.montar_soltos()
        self.atribuir_lados()
        self.montar_comerciantes()
        self.distribuir_lados()
        self.numerar()
        self.datas_de_registro()
        self.armadilhas_de_texto()
        self.montar_extratos()
        self.sinais_fora_do_corpus()
        self.estatisticas_das_contas()
        return self

    def montar_r1(self):
        central = self.conta_id_novo("SER")
        self.redes["R-1"] = dict(rede_id="R-1", golpe="anuncio_falso", contas=[], conta_central=central)
        ini, fim = datetime(2026, 10, 30), datetime(2026, 11, 27, 22, 0)
        # 9 laranjas, 3 por banco; 3 antigas. Marcos (a da Ana) e João vêm do exemplo.
        fixas = [
            dict(cod="AUR", cid="AUR-0001-0045123-9", titular="MARCOS SILVA LIMA", cpf="***.123.456-**",
                 chave="83991234567", aberta=date(2026, 11, 5)),
            dict(cod="LIT", cid="LIT-0002-0099881-1", titular="JOAO PEREIRA SOUZA", cpf="***.554.210-**",
                 chave="jp.ofertas.vendas@mail.example", aberta=date(2025, 6, 10)),
        ]
        for f in fixas:
            self.nova_conta(f["cod"], "laranja", "R-1", f["aberta"], f["titular"], f["cpf"], chave=f["chave"], cid=f["cid"])
        cods = ["AUR", "AUR", "LIT", "LIT", "SER", "SER", "SER"]
        abertas = [date(2026, 10, 31), date(2026, 11, 2), date(2026, 11, 8), date(2026, 11, 12), date(2026, 11, 18),
                   date(2024, 3, 22), date(2025, 9, 3)]
        for cod, ab in zip(cods, abertas):
            self.nova_conta(cod, "laranja", "R-1", ab)
        laranjas = [c for c in self.contas if self.contas[c]["rede"] == "R-1"]
        self.redes["R-1"]["contas"] = laranjas
        # cada laranja trabalha numa janela: começa depois de aberta e as mais novas recebem no fim
        janelas = {}
        for cid in laranjas:
            ab = datetime.fromisoformat(self.contas[cid]["aberta_em"])
            comeco = max(ini, ab + timedelta(days=1))
            janelas[cid] = (comeco, fim)
        ultima = max(laranjas, key=lambda c: self.contas[c]["aberta_em"])  # a mais nova: só contestações recentes
        janelas[ultima] = (datetime(2026, 11, 22), fim)
        # 52 vítimas: 18 com os dois, 12 só BO e 22 só contestação
        lados = ["ambos"] * 18 + ["bo"] * 12 + ["med"] * 22
        self.r.shuffle(lados)
        # a Ana é a primeira, com os dois lados
        lados.remove("ambos")
        lados.insert(0, "ambos")
        produtos = KITS["anuncio_falso"]["produtos"]
        for i, lado in enumerate(lados):
            if i == 0:
                v = self.vitima_fixa_ana()
            else:
                cid = laranjas[i % len(laranjas)] if i < 19 else self.r.choice(laranjas)
                quando = self.momento(*janelas[cid])
                prod = self.r.choice(produtos[:2] * 3 + produtos)  # moto é a maioria
                v = self.nova_vitima("R-1", "anuncio_falso", cid, quando, lado, produto=prod)
            v["lado"] = lado

    def vitima_fixa_ana(self):
        quando = datetime(2026, 11, 26, 19, 2)
        v = dict(vid=len(self.vitimas), nome="Ana Beatriz Cavalcanti", genero="F", telefone="83988776655", banco="LIT",
                 rede="R-1", golpe="anuncio_falso", conta="AUR-0001-0045123-9", chave="83991234567",
                 pago_em=quando, valor=800.0, e2e=self.e2e("LIT", quando),
                 historia=dict(produto="moto 160 cilindradas 2019", preco_anunciado=3500), lado="ambos", fixa="ana")
        self.vitimas.append(v)
        return v

    def nova_vitima(self, rede, golpe, conta, quando, lado, produto=None, valor=None):
        genero, nome = self.nome()
        lo, hi = FAIXA_VALOR[golpe]
        if valor is None:
            valor = float(self.r.randint(lo // 10, hi // 10) * 10) if golpe != "encomenda" else round(self.r.uniform(lo, hi), 2)
        historia = {}
        if golpe == "anuncio_falso":
            produto = produto or self.r.choice(KITS["anuncio_falso"]["produtos"])
            historia = dict(produto=produto[0], preco_anunciado=produto[1])
        v = dict(vid=len(self.vitimas), nome=nome, genero=genero, telefone=self.telefone(), banco=self.r.choice(COD_BANCOS),
                 rede=rede, golpe=golpe, conta=conta, chave=self.contas[conta]["chaves_pix"][0], pago_em=quando,
                 valor=valor, historia=historia, lado=lado)
        v["e2e"] = self.e2e(v["banco"], quando)
        self.vitimas.append(v)
        return v

    def montar_rede_menor(self, rede_id, golpe, n, n_contas, janela):
        ini, fim = janela
        central = self.conta_id_novo(self.r.choice(COD_BANCOS))
        contas = []
        for k in range(n_contas):
            ab = (ini - timedelta(days=self.r.randint(2, 20))).date()
            if k == 1 and self.r.random() < 0.5:
                ab = date(2023, self.r.randint(1, 12), self.r.randint(1, 28))
            contas.append(self.nova_conta(self.r.choice(COD_BANCOS), "laranja", rede_id, ab))
        self.redes[rede_id] = dict(rede_id=rede_id, golpe=golpe, contas=contas, conta_central=central)
        for i in range(n):
            self.nova_vitima(rede_id, golpe, contas[i % n_contas], self.momento(ini, fim), None)

    def montar_soltos(self):
        golpes = list(GOLPES_SOLTOS)
        self.r.shuffle(golpes)
        golpes = golpes[:N_SOLTOS]
        # armadilhas de conta: homônimo e vizinho a 1 dígito (sempre com BO)
        especiais = [
            dict(armadilha="homonimo", golpe="falso_ingresso", cod="SER", cid="SER-0002-0054410-6",
                 titular="MARCOS FERREIRA LIMA", cpf="***.987.654-**", chave="marcos.ingressos@mail.example",
                 aberta=date(2026, 9, 12), lado="ambos"),
            dict(armadilha="vizinho_1_digito", golpe="falso_aluguel", cod="LIT", cid="LIT-0006-0071839-0",
                 titular="FERNANDA COSTA RAMOS", cpf="***.640.233-**", chave="83991234568",
                 aberta=date(2026, 11, 10), lado="bo"),
        ]
        for e in especiais:
            cid = self.nova_conta(e["cod"], "solto", None, e["aberta"], e["titular"], e["cpf"], chave=e["chave"], cid=e["cid"])
            ab = datetime.fromisoformat(self.contas[cid]["aberta_em"]) + timedelta(days=3)
            v = self.nova_vitima(None, e["golpe"], cid, self.momento(max(ab, INICIO), FIM - timedelta(days=2)), e["lado"])
            v["armadilha"] = e["armadilha"]
        for golpe in golpes:
            quando = self.momento(INICIO, FIM)
            if self.r.random() < 0.6:
                ab = (quando - timedelta(days=self.r.randint(3, 40))).date()
            else:
                ab = date(self.r.randint(2019, 2025), self.r.randint(1, 12), self.r.randint(1, 28))
            situacao = "fraudulent_access" if golpe == "falsa_central" and self.r.random() < 0.5 else "scam"
            cid = self.nova_conta(self.r.choice(COD_BANCOS), "solto", None, ab)
            v = self.nova_vitima(None, golpe, cid, quando, None)
            v["situacao_tipo"] = situacao

    def atribuir_lados(self):
        """Sorteia os lados das redes menores e dos soltos para o corpus inteiro bater 50/30/20 (a R-1 é fixa)."""
        meta = {"ambos": TOTAL_VITIMAS // 2, "bo": TOTAL_VITIMAS * 3 // 10}
        meta["med"] = TOTAL_VITIMAS - meta["ambos"] - meta["bo"]
        for v in self.vitimas:
            if v["lado"] is not None:
                meta[v["lado"]] -= 1
        meta["med"] -= 2  # as contestações dos comerciantes honestos
        livres = [v for v in self.vitimas if v["lado"] is None]
        assert sum(meta.values()) == len(livres) and min(meta.values()) >= 0, (meta, len(livres))
        lados = [lado for lado, n in meta.items() for _ in range(n)]
        self.r.shuffle(lados)
        for v, lado in zip(livres, lados):
            v["lado"] = lado

    def montar_comerciantes(self):
        # dois comerciantes honestos: contas antigas, muitos pagadores, repasse lento, 1 contestação de desacordo cada
        defs = [("AUR", "JOSE CARLOS ARAUJO", date(2021, 3, 15), "ventilador", 0),
                ("SER", "MARIA DAS GRACAS FARIAS", date(2019, 8, 2), "kit de panelas", 1)]
        self.comerciantes = []
        for cod, titular, ab, produto, marc_antigas in defs:
            cid = self.nova_conta(cod, "honesta", None, ab, titular, chave_tipo="email")
            self.contas[cid]["marcacoes_antigas"] = marc_antigas
            self.contas[cid]["notificacoes_antigas"] = marc_antigas
            quando = self.momento(datetime(2026, 10, 1), datetime(2026, 11, 15))
            v = self.nova_vitima(None, "desacordo_comercial", cid, quando, "med")
            v["historia"] = dict(produto=produto, loja=titular)
            v["armadilha"] = "comerciante_honesto"
            self.comerciantes.append(cid)

    def distribuir_lados(self):
        for v in self.vitimas:
            v["tem_bo"] = v["lado"] in ("ambos", "bo")
            v["tem_med"] = v["lado"] in ("ambos", "med")

    def numerar(self):
        # BO-0001 é a Ana; os demais ids são embaralhados para a ordem não entregar a rede
        com_bo = [v for v in self.vitimas if v["tem_bo"]]
        com_med = [v for v in self.vitimas if v["tem_med"]]
        resto = [v for v in com_bo if v.get("fixa") != "ana"]
        self.r.shuffle(resto)
        for i, v in enumerate([com_bo[0]] + resto, start=1):
            v["bo_id"] = f"BO-{i:04d}"
        self.r.shuffle(com_med)
        protocolos = self.r.sample(range(100, 999999), len(com_med))
        for i, v in enumerate(com_med, start=1):
            v["med_id"] = f"MED-{i:04d}"
            v["protocolo"] = f"MED-2026-{protocolos[i - 1]:06d}"
        # recuperacao_id na ordem de abertura
        for v in com_med:
            v["aberta_em"] = self.abertura(v)
        for i, v in enumerate(sorted(com_med, key=lambda v: (v["aberta_em"], v["med_id"])), start=1):
            v["recuperacao_id"] = f"RV-2026-{i:06d}"

    def abertura(self, v):
        if v.get("fixa") == "ana":
            return v["pago_em"] + timedelta(minutes=38)
        r = self.r.random()
        if r < 0.5:
            atraso = timedelta(minutes=self.r.randint(15, 300))
        elif r < 0.85:
            atraso = timedelta(days=self.r.randint(1, 5), minutes=self.r.randint(0, 600))
        else:
            atraso = timedelta(days=self.r.randint(6, 30))
        t = v["pago_em"] + atraso
        limite = datetime(2026, 11, 27, 23, 30)
        return min(t, limite)

    def datas_de_registro(self):
        com_bo = [v for v in self.vitimas if v["tem_bo"]]
        candidatos = [v for v in com_bo if v["pago_em"].date() >= date(2026, 11, 18) and v.get("fixa") != "ana"]
        r1 = [v for v in candidatos if v["rede"] == "R-1"]
        outros = [v for v in candidatos if v["rede"] != "R-1"]
        lote = {v["vid"] for v in self.r.sample(r1, min(5, len(r1)))} | {v["vid"] for v in self.r.sample(outros, min(6, len(outros)))}
        for v in com_bo:
            d = v["pago_em"].date()
            if v.get("fixa") == "ana":
                reg = date(2026, 11, 27)
            elif v["vid"] in lote or d >= date(2026, 11, 27):
                reg = max(d, date(2026, 11, 27) + timedelta(days=self.r.randint(0, 1)))
            else:
                reg = min(d + timedelta(days=self.r.choice([0, 0, 1, 1, 1, 2, 3, 5, 7, 10])), date(2026, 11, 26))
            v["registrado_em"] = reg
        self.lote = sorted(v["bo_id"] for v in com_bo if v["registrado_em"] >= date(2026, 11, 27))

    def armadilhas_de_texto(self):
        com_bo = [v for v in self.vitimas if v["tem_bo"]]
        r1_bo = [v for v in com_bo if v["rede"] == "R-1" and v["conta"] == "AUR-0001-0045123-9" and v.get("fixa") != "ana"]
        for v in self.r.sample(r1_bo, 2):
            v["armadilha"] = "chave_digitada_errada"
            v["chave_escrita"] = v["chave"][:-2] + v["chave"][-1] + v["chave"][-2]
        # parágrafo de escrivão em ~15% dos BOs, de redes diferentes
        for v in com_bo:
            v["escrivao"] = self.r.random() < 0.15
            v["central_feiraja"] = v["golpe"] in GOLPES_FEIRAJA and self.r.random() < 0.55
            v["dado_vitima"] = self.r.random() < 0.2
        ana = next(v for v in com_bo if v.get("fixa") == "ana")
        ana.update(escrivao=False, central_feiraja=False, dado_vitima=True)
        for v in com_bo:
            v["comprovante"] = self.r.random() < 0.4
            v["conversa"] = self.r.random() < 0.25 and bool(KITS[v["golpe"]]["frases"])
            v["erro_corrigido"] = None
            if v["comprovante"] and self.r.random() < 0.12 and v.get("armadilha") is None:
                if self.r.random() < 0.5:
                    v["erro_corrigido"] = dict(campo="valor", escrito=v["valor"] - self.r.choice([50, 100, 30]))
                else:
                    v["erro_corrigido"] = dict(campo="hora", escrito=(v["pago_em"] + timedelta(hours=self.r.choice([-2, -1, 1, 2]))).strftime("%H:%M"))
        ana.update(comprovante=True, conversa=True, erro_corrigido=None)

    def montar_extratos(self):
        self.lancamentos = {cid: [] for cid in self.contas}
        destino_solto = {}
        for v in self.vitimas:
            self.lancamentos[v["conta"]].append(dict(em=v["pago_em"], tipo="entrada", valor=v["valor"], contraparte="pagador", e2e=v["e2e"]))
        # pagadores que não registraram nada (vítimas que não fizeram BO nem contestação)
        for rid, rede in self.redes.items():
            golpe = rede["golpe"]
            for cid in rede["contas"]:
                ents = [l["em"] for l in self.lancamentos[cid]]
                ini, fim = min(ents), max(ents)
                for _ in range(self.r.randint(8, 25) if rid == "R-1" else self.r.randint(3, 12)):
                    quando = self.momento(ini, max(fim, ini + timedelta(hours=1)))
                    lo, hi = FAIXA_VALOR[golpe]
                    self.lancamentos[cid].append(dict(em=quando, tipo="entrada", valor=float(self.r.randint(lo // 10, hi // 10) * 10),
                                                      contraparte="pagador", e2e=self.e2e(self.r.choice(COD_BANCOS), quando)))
        for cid, conta in self.contas.items():
            ls = self.lancamentos[cid]
            if conta["papel"] == "laranja":
                central = self.redes[conta["rede"]]["conta_central"]
                for e in list(ls):
                    ls.append(dict(em=e["em"] + timedelta(minutes=self.r.randint(1, 10)), tipo="saida",
                                   valor=round(e["valor"] - self.r.choice([0, 0, 0, 0, 5]), 2), contraparte=central, e2e=None))
            elif conta["papel"] == "solto":
                destino_solto[cid] = self.conta_id_novo(self.r.choice(COD_BANCOS))
                for e in list(ls):
                    ls.append(dict(em=e["em"] + timedelta(minutes=self.r.randint(5, 240)), tipo="saida",
                                   valor=round(e["valor"] * self.r.choice([1.0, 0.9, 0.95]), 2), contraparte=destino_solto[cid], e2e=None))
            else:  # honesta: muitas vendas pequenas e pagamentos espaçados a fornecedores
                fornecedor = self.conta_id_novo(self.r.choice(COD_BANCOS))
                inicio = datetime(2026, 9, 1)
                for _ in range(self.r.randint(90, 140)):
                    quando = self.momento(inicio, datetime(2026, 11, 27, 20, 0))
                    ls.append(dict(em=quando, tipo="entrada", valor=round(self.r.uniform(15, 300), 2), contraparte="pagador",
                                   e2e=self.e2e(self.r.choice(COD_BANCOS), quando)))
                semana = inicio + timedelta(days=6)
                while semana < datetime(2026, 11, 27):
                    ls.append(dict(em=semana.replace(hour=8, minute=0), tipo="saida", valor=round(self.r.uniform(1500, 3500), 2),
                                   contraparte=fornecedor, e2e=None))
                    semana += timedelta(days=7)
            ls.sort(key=lambda l: (l["em"], l["tipo"]))

    def sinais_fora_do_corpus(self):
        """Contas de golpe solto que também parecem laranjas, para nenhum sinal sozinho separar as redes.

        O DICT conta as notificações e marcações do Brasil inteiro, não só as das vítimas deste corpus, e o
        golpista solto também repassa rápido. Sem isso, "notificações >= 2" achava as 19 laranjas com 1 conta
        de fora (auditoria do placar). Sorteio à parte: não mexe no resto do mundo, nas fichas nem nos textos.
        """
        r = random.Random(SEMENTE + 3)
        soltos = sorted(cid for cid, conta in self.contas.items() if conta["papel"] == "solto")
        for cid in soltos:
            if r.random() < 0.12:
                n = r.randint(1, 4)
                self.contas[cid]["notificacoes_antigas"] = n
                self.contas[cid]["marcacoes_antigas"] = r.randint(0, min(n, 2))
        # só contas sem contestação: o status do MED depende do saldo na hora em que ela foi aberta
        com_med = {v["conta"] for v in self.vitimas if v["tem_med"]}
        for cid in soltos:
            if cid not in com_med and r.random() < 0.3:
                ls = self.lancamentos[cid]
                entradas = sorted(l["em"] for l in ls if l["tipo"] == "entrada")
                saidas = sorted((l for l in ls if l["tipo"] == "saida"), key=lambda l: l["em"])
                for quando, saida in zip(entradas, saidas):
                    saida["em"] = quando + timedelta(minutes=r.randint(2, 9))
                ls.sort(key=lambda l: (l["em"], l["tipo"]))

    def estatisticas_das_contas(self):
        ref = datetime.combine(DATA_REFERENCIA, datetime.min.time())
        meds_por_conta = {}
        for v in self.vitimas:
            if v["tem_med"]:
                meds_por_conta.setdefault(v["conta"], []).append(v)
        for v in self.vitimas:
            if v["tem_med"]:
                recente = ref - v["aberta_em"] < timedelta(days=7)
                # o MED só devolve o que ainda está na conta quando a contestação é aberta
                saldo = sum(l["valor"] if l["tipo"] == "entrada" else -l["valor"]
                            for l in self.lancamentos[v["conta"]] if l["em"] <= v["aberta_em"])
                if recente:
                    v["status"] = "em_analise"
                elif v["golpe"] == "desacordo_comercial" or saldo < v["valor"]:
                    v["status"] = "rejeitada"
                else:
                    v["status"] = "aprovada"
                v["aceita_como_fraude"] = (not recente) and v["golpe"] != "desacordo_comercial" and self.r.random() < 0.8
        for cid, conta in self.contas.items():
            ls = self.lancamentos[cid]
            janela = [l for l in ls if l["tipo"] == "entrada" and ref - l["em"] <= timedelta(days=30)]
            conta["pagadores_distintos_30d"] = len(janela)
            atrasos = []
            for l in ls:
                if l["tipo"] != "entrada":
                    continue
                prox = [s["em"] for s in ls if s["tipo"] == "saida" and s["em"] > l["em"]]
                if prox:
                    atrasos.append((min(prox) - l["em"]).total_seconds() / 60)
            conta["repasse_mediano_min"] = round(statistics.median(atrasos), 1) if atrasos else 0.0
            conta["saldo_atual"] = round(sum(l["valor"] if l["tipo"] == "entrada" else -l["valor"] for l in ls), 2)
            if conta["papel"] == "honesta":
                conta["saldo_atual"] = round(conta["saldo_atual"] % 9000 + 1200, 2)
            meds = meds_por_conta.get(cid, [])
            conta["notificacoes_recebidas"] = len(meds) + conta.get("notificacoes_antigas", 0)
            conta["marcacoes_fraude"] = sum(1 for v in meds if v["aceita_como_fraude"]) + conta.get("marcacoes_antigas", 0)
        r1 = self.redes["R-1"]["contas"]
        assert not all(self.contas[c]["marcacoes_fraude"] > 0 for c in r1), "marcações sozinhas achariam a R-1"


# ---------- formas escritas ----------

def formas_telefone(t: str) -> list[str]:
    ddd, n = t[:2], t[2:]
    return [f"({ddd}) {n[:5]}-{n[5:]}", f"{ddd} {n[0]} {n[1:5]} {n[5:]}", t, f"+55 {ddd} {n[:5]}-{n[5:]}",
            f"{ddd} {n[:5]}-{n[5:]}", f"({ddd}){n}", f"{ddd}.{n[:5]}.{n[5:]}"]


def formas_chave(k: str) -> list[str]:
    if "@" in k:
        u, d = k.split("@")
        return [k, k, u.capitalize() + "@" + d, f"{u} @ {d}", k.upper()]
    if "-" in k and len(k) == 36:
        return [k, k, k.replace("-", ""), k.upper()]
    return formas_telefone(k)


def formas_nome(n: str) -> list[str]:
    p = n.split()
    primeiro, ultimo = p[0], p[-1]
    meio = " ".join(x[0] for x in p[1:-1])
    return [n, f"{primeiro} {meio} {ultimo}".replace("  ", " "), f"{primeiro} {meio}. {ultimo}".replace(" .", ""),
            ". ".join(x[0] for x in p[:-1]) + ". " + ultimo, f"{primeiro.title()} {ultimo.title()}",
            primeiro.title(), n.title(), n.lower()]


def formas_banco(cod: str) -> list[str]:
    return [BANCOS[cod]["nome"]] + BANCOS[cod]["apelidos"]


def formas_conta(cid: str, cod: str, r: random.Random) -> list[str]:
    _, ag, cc, dv = cid.split("-")
    banco = r.choice(formas_banco(cod))
    return [f"{banco} ag {int(ag)} cc {int(cc)}-{dv}", f"agência {ag} conta {cc}-{dv}", f"ag {int(ag)} conta {int(cc)}-{dv}",
            f"agência {int(ag)}, conta {int(cc)}-{dv}"]


def formas_valor(v: float) -> list[str]:
    inteiro = int(v)
    centavos = f"{v:.2f}".split(".")[1]
    milhar = f"{inteiro:,}".replace(",", ".")
    if centavos != "00":
        return [f"R$ {milhar},{centavos}", f"{milhar},{centavos}"]
    return [f"R$ {milhar},00", f"R$ {milhar}", f"{inteiro} reais", f"{milhar} reais", f"R$ {inteiro}"]


def comprovante(v, conta, r: random.Random) -> str:
    t = v["pago_em"].strftime("%d/%m/%Y %H:%M")
    valor = "R$ " + f"{v['valor']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    banco = conta["banco"]
    _, ag, cc, dv = conta["conta_id"].split("-")
    modelo = r.randint(0, 2)
    if modelo == 0:
        return (f"COMPROVANTE DE TRANSFERÊNCIA PIX\nData: {t}\nValor: {valor}\nDestino: {conta['titular_nome']}\n"
                f"CPF: {conta['titular_cpf_mascarado']}\nInstituição: {banco.upper()}\nChave Pix: {v['chave']}\nID: {v['e2e']}")
    if modelo == 1:
        return (f"Pix enviado\n{valor}\nPara: {conta['titular_nome']}\n{banco.upper()}\nAgência: {ag} Conta: {cc}-{dv}\n"
                f"{t}\nID da transação: {v['e2e']}")
    return (f"Comprovante Pix\nValor: {valor}\nData: {t}\nRecebedor: {conta['titular_nome']}\n"
            f"CPF/CNPJ: {conta['titular_cpf_mascarado']}\nInstituição: {banco}\nChave: {v['chave']}\nE2E: {v['e2e']}")


# ---------- saídas ----------

def fichas(m: Mundo) -> list[dict]:
    r = random.Random(SEMENTE + 1)
    saida = []
    for v in m.vitimas:
        conta = m.contas[v["conta"]]
        kit = KITS[v["golpe"]]
        base = dict(golpe=v["golpe"], rede=v["rede"], historia=v["historia"], persona=kit.get("persona"),
                    vitima=dict(nome=v["nome"], genero=v["genero"]), valor=v["valor"],
                    pago_em=v["pago_em"].strftime("%Y-%m-%dT%H:%M"), banco_recebedor=conta["banco"])
        if v["tem_bo"]:
            obrig = {}
            permitidos = {"chave": [v["chave"]], "conta": [conta["conta_id"]], "cpf": [conta["titular_cpf_mascarado"]]}
            estilo = r.sample(ESTILOS, r.choice([1, 2]))
            if v.get("fixa") == "ana":
                obrig = dict(chave="(83) 99123-4567", nome="MARCOS S LIMA", banco="banco aurora", valor="R$ 800",
                             telefone_vitima="83 98877-6655", sac_banco_vitima=SAC_0800["LIT"])
                estilo = ["longo"]
                frases = ["tenho mais 3 interessado, se mandar o sinal hj ela é sua"]
            else:
                modo = r.random()
                chave_escrita = v.get("chave_escrita", v["chave"])
                if v.get("armadilha") == "chave_digitada_errada":
                    obrig["chave"] = r.choice(formas_chave(chave_escrita)[:3])
                    obrig["nome"] = r.choice(formas_nome(conta["titular_nome"])[:4])
                    obrig["banco"] = r.choice(formas_banco(conta["cod"]))
                    permitidos["chave"].append(chave_escrita)
                elif modo < 0.75:
                    obrig["chave"] = r.choice(formas_chave(v["chave"]))
                elif modo < 0.92:
                    obrig["conta"] = r.choice(formas_conta(conta["conta_id"], conta["cod"], r))
                if "chave_digitada_errada" != v.get("armadilha"):
                    if r.random() < 0.7:
                        obrig["nome"] = r.choice(formas_nome(conta["titular_nome"]))
                    if r.random() < 0.8 and "conta" not in obrig:
                        obrig["banco"] = r.choice(formas_banco(conta["cod"]))
                if modo >= 0.92:  # sem chave nem conta no texto: nome e banco
                    obrig["nome"] = r.choice(formas_nome(conta["titular_nome"])[:3])
                    obrig["banco"] = r.choice(formas_banco(conta["cod"]))
                if v.get("armadilha") == "homonimo":
                    obrig.update(nome="MARCOS LIMA", cpf=conta["titular_cpf_mascarado"], banco="Banco Serra")
                if v.get("armadilha") == "vizinho_1_digito":
                    obrig.update(chave=v["chave"], nome="FERNANDA C RAMOS", banco="banco litoral")
                erro = v["erro_corrigido"]
                if erro and erro["campo"] == "valor":
                    obrig["valor"] = formas_valor(erro["escrito"])[0]
                else:
                    obrig["valor"] = r.choice(formas_valor(v["valor"]))
                if erro and erro["campo"] == "hora":
                    obrig["hora"] = erro["escrito"]
                if v["dado_vitima"]:
                    obrig["telefone_vitima"] = r.choice(formas_telefone(v["telefone"])[:5])
                    obrig["sac_banco_vitima"] = SAC_0800[v["banco"]]
                if v["central_feiraja"]:
                    obrig["central_feiraja"] = CENTRAL_FEIRAJA
            if v.get("fixa") != "ana":
                frases = r.sample(kit["frases"], min(len(kit["frases"]), r.choice([1, 1, 2]))) if kit["frases"] else []
            anexos = []
            if v["comprovante"]:
                anexos.append(dict(tipo="comprovante_pix", texto=comprovante(v, conta, r)))
            if v["conversa"]:
                # na conversa, o golpista escreve a chave certa, mesmo quando a vítima errou no BO
                chave_conversa = obrig.get("chave")
                if v.get("armadilha") == "chave_digitada_errada":
                    chave_conversa = r.choice(formas_chave(v["chave"])[:3])
                anexos.append(dict(tipo="conversa", escrever=True,
                                   obrigatorias=[r.choice(kit["frases"])] + ([chave_conversa] if chave_conversa and r.random() < 0.5 else [])))
            if v.get("armadilha") == "chave_digitada_errada":
                anexos = []  # sem print: a chave certa no anexo tornaria a ligação exata
            delegacia = "DP Mangabeira" if v.get("fixa") == "ana" else r.choice(DELEGACIAS)
            saida.append(dict(id=v["bo_id"], tipo="bo", **base, delegacia=delegacia,
                              registrado_em=v["registrado_em"].isoformat(), estilo=estilo,
                              pessoa=r.choice(["1a", "3a"]), formas_obrigatorias=obrig, frases_golpista=frases,
                              erro_corrigido_pelo_comprovante=(dict(campo=v["erro_corrigido"]["campo"],
                                                                    escrito_no_texto=obrig[v["erro_corrigido"]["campo"]])
                                                               if v["erro_corrigido"] else None),
                              paragrafo_escrivao=ESCRIVAO if v["escrivao"] else None,
                              permitidos=dict(permitidos, telefone_vitima=[v["telefone"]], sac=list(SAC_0800.values()),
                                              central_feiraja=[CENTRAL_FEIRAJA]),
                              anexos=anexos))
        if v["tem_med"]:
            obrig = dict(valor=r.choice(formas_valor(v["valor"])))
            if v["golpe"] != "desacordo_comercial":
                if r.random() < 0.5:
                    obrig["nome"] = r.choice(formas_nome(conta["titular_nome"])[3:])
                if r.random() < 0.25:
                    obrig["chave"] = r.choice(formas_chave(v["chave"]))
            if v.get("fixa") == "ana":
                obrig = dict(valor="800 reais", nome="Marcos")
            saida.append(dict(id=v["med_id"], tipo="contestacao", **base, estilo=r.sample(["curto", "longo", "minusculo", "formal", "giria"], 1),
                              canal=r.choice(["chat do app", "telefone"]), formas_obrigatorias=obrig,
                              permitidos=dict(chave=[v["chave"]], conta=[conta["conta_id"]], telefone_vitima=[v["telefone"]],
                                              sac=list(SAC_0800.values()), central_feiraja=[CENTRAL_FEIRAJA],
                                              cpf=[conta["titular_cpf_mascarado"]]),
                              limite_caracteres=2000))
    return sorted(saida, key=lambda f: f["id"])


def contestacoes_sem_texto(m: Mundo) -> list[dict]:
    regs = []
    for v in m.vitimas:
        if not v["tem_med"]:
            continue
        regs.append(dict(id=v["med_id"], protocolo=v["protocolo"], recuperacao_id=v["recuperacao_id"],
                         aberta_em=v["aberta_em"].strftime("%Y-%m-%dT%H:%M"),
                         situacao_tipo=v.get("situacao_tipo", "scam"), status=v["status"], e2e=v["e2e"], valor=v["valor"],
                         pago_em=v["pago_em"].strftime("%Y-%m-%dT%H:%M"), conta_recebedora=v["conta"], chave_pix=v["chave"]))
    return sorted(regs, key=lambda c: c["id"])


def gabarito(m: Mundo) -> dict:
    def item_ids(v):
        return [i for i in (v.get("bo_id"), v.get("med_id")) if i]

    def grupo(v):
        return v["rede"] or f"solto:{v['vid']}"

    redes = []
    for rid, rede in m.redes.items():
        itens = sorted(i for v in m.vitimas if v["rede"] == rid for i in item_ids(v))
        redes.append(dict(rede_id=rid, itens=itens, contas=sorted(rede["contas"]), conta_central=rede["conta_central"]))
    soltos = sorted(i for v in m.vitimas if v["rede"] is None for i in item_ids(v))
    ana = next(v for v in m.vitimas if v.get("fixa") == "ana")
    por_arm = {a: [v for v in m.vitimas if v.get("armadilha") == a] for a in ("homonimo", "vizinho_1_digito", "chave_digitada_errada")}

    def um_por_grupo(vs, campo="bo_id"):
        vistos, saida = set(), []
        for v in sorted(vs, key=lambda v: v[campo]):
            if grupo(v) not in vistos:
                vistos.add(grupo(v))
                saida.append(v[campo])
        return saida

    com_bo = [v for v in m.vitimas if v["tem_bo"]]
    emprego = [rid for rid, r in m.redes.items() if r["golpe"] == "falso_emprego"]
    roteiro = [min(v["bo_id"] for v in com_bo if v["rede"] == rid) for rid in emprego]
    homo, viz = por_arm["homonimo"][0], por_arm["vizinho_1_digito"][0]
    armadilhas = [
        dict(tipo="homonimo", itens=[ana["bo_id"], homo["bo_id"]],
             nao_pode_juntar=True,
             nota="MARCOS LIMA do homônimo é MARCOS FERREIRA LIMA (Banco Serra, CPF ***.987.654-**); o da R-1 é ***.123.456-**."),
        dict(tipo="chave_digitada_errada", itens=[ana["bo_id"]] + sorted(v["bo_id"] for v in por_arm["chave_digitada_errada"]),
             nao_pode_juntar=False,
             nota="Os BOs escrevem 83991234576 (dois dígitos vizinhos trocados), com nome e banco compatíveis: ligação provável."),
        dict(tipo="vizinho_1_digito", itens=[ana["bo_id"], viz["bo_id"]], nao_pode_juntar=True,
             nota="83991234568 está a 1 dígito de 83991234567, mas é de FERNANDA COSTA RAMOS, no Banco Litoral."),
        dict(tipo="mesmo_roteiro", itens=roteiro, nao_pode_juntar=True,
             nota=f"{', '.join(emprego)} usam o mesmo kit (Juliana, Conecta Talentos, mesmas frases), com contas diferentes."),
        dict(tipo="texto_escrivao", itens=um_por_grupo([v for v in com_bo if v["escrivao"]]), nao_pode_juntar=True,
             nota=f"Mesmo parágrafo padrão de delegacia em {sum(v['escrivao'] for v in com_bo)} BOs; aqui, um por grupo."),
        dict(tipo="dado_da_vitima", itens=um_por_grupo([v for v in com_bo if v["dado_vitima"]]), nao_pode_juntar=True,
             nota="Telefone da própria vítima e 0800 do banco dela; aqui, um BO por grupo."),
        dict(tipo="dado_generico", itens=um_por_grupo([v for v in com_bo if v["central_feiraja"]]), nao_pode_juntar=True,
             nota=f"{CENTRAL_FEIRAJA} é a central do FeiraJá, em {sum(v['central_feiraja'] for v in com_bo)} BOs de golpes diferentes; aqui, um por grupo."),
    ]
    for cid in m.comerciantes:
        med = next(v["med_id"] for v in m.vitimas if v["conta"] == cid)
        armadilhas.append(dict(tipo="comerciante_honesto", itens=[cid, med], nao_pode_juntar=True,
                               nota="Conta antiga, muitos pagadores, repasse lento e 1 contestação de desacordo comercial: não é suspeita."))

    # Homônimos que o sorteio criou sem querer: mesmo primeiro e último nome do titular, em grupos diferentes.
    # Ficam declarados para o placar contar como fusão errada quem juntar os dois pelo nome.
    def primeiro_e_ultimo(nome):
        partes = nome.split()
        return f"{partes[0]} {partes[-1]}"

    planejado = primeiro_e_ultimo(m.contas[ana["conta"]]["titular_nome"])  # MARCOS LIMA, a armadilha de cima
    por_nome = {}
    for v in sorted(m.vitimas, key=lambda v: v["vid"]):
        conta = m.contas[v["conta"]]
        por_nome.setdefault(primeiro_e_ultimo(conta["titular_nome"]), {}).setdefault(grupo(v), (v, conta))
    for nome, grupos in sorted(por_nome.items()):
        if nome == planejado or len(grupos) < 2:
            continue
        pares = [grupos[g] for g in sorted(grupos)]
        titulares = " e ".join(f"{c['titular_nome']} ({c['banco']}, CPF {c['titular_cpf_mascarado']})" for _, c in pares)
        armadilhas.append(dict(tipo="homonimo", itens=[min(item_ids(v)) for v, _ in pares], nao_pode_juntar=True,
                               nota=f"{nome}: {titulares}. Homônimo do sorteio, não planejado: não juntar pelo nome."))
    das_redes = {c for r in redes for c in r["contas"]}
    vitimas = {f"V-{v['vid'] + 1:04d}": item_ids(v) for v in sorted(m.vitimas, key=lambda v: v["vid"])}
    return dict(vitimas=vitimas, redes=redes, soltos=soltos, armadilhas=armadilhas,
                contas_honestas=sorted(c for c in m.contas if c not in das_redes))


DESCRICOES_COAF = {
    "laranja": "Conta recebe Pix de muitos pagadores diferentes, com valores parecidos, e repassa quase tudo em poucos "
               "minutos para uma mesma conta de outro banco. Saldo mantido perto de zero e movimentação incompatível "
               "com o perfil do titular.",
    "solto": "Conta recebe Pix de pessoa sem relação aparente com o titular e transfere o valor no mesmo dia para "
             "conta de terceiro.",
    "central": "Conta recebe transferências frequentes de contas recém-movimentadas de outros bancos e saca ou "
               "transfere os valores no mesmo dia.",
    "ruido": "Depósitos em espécie fracionados abaixo de R$ 10 mil, seguidos de transferência integral para uma conta "
             "de terceiro.",
}


def comunicacoes_coaf(m: Mundo) -> list[dict]:
    """Histórico do COAF simulado (ESCOPO, Bloco 5): o que os bancos já tinham comunicado antes da data de referência.

    Usa um sorteio próprio, para não mexer no mundo nem nas fichas. A movimentação sai agregada dos extratos.
    Cada comunicação traz as chaves Pix da conta, para o COAF casar alvos `chave:` do pedido.
    """
    r = random.Random(SEMENTE + 2)
    corte_max, hoje = date(2026, 11, 25), date(2026, 11, 27)
    saida = []

    def chaves_da_conta(cid):
        # As chaves como o banco guarda (contas.jsonl); conta que só aparece nos extratos não tem chave conhecida.
        return list(m.contas[cid]["chaves_pix"]) if cid in m.contas else []

    def comunicar(cid, papel, ls, titular, cpf, r=r):
        ents = sorted(l["em"] for l in ls if l["tipo"] == "entrada")
        if not ents:
            return False
        ini = ents[0].date()
        fim = min(ini + timedelta(days=r.randint(6, 20)), corte_max)
        no_periodo = [l for l in ls if ini <= l["em"].date() <= fim]
        if fim < ini or not any(l["tipo"] == "entrada" for l in no_periodo):
            return False
        enviado = {}
        for l in no_periodo:
            if l["tipo"] == "saida":
                enviado[l["contraparte"]] = enviado.get(l["contraparte"], 0) + l["valor"]
        saida.append(dict(banco=cid[:3], comunicada_em=min(fim + timedelta(days=r.randint(1, 3)), hoje).isoformat(),
                          tipo="suspeita", conta_id=cid, titular_nome=titular, titular_cpf_mascarado=cpf,
                          chaves_pix=chaves_da_conta(cid),
                          movimentacao=dict(periodo=[ini.isoformat(), fim.isoformat()],
                                            creditos=round(sum(l["valor"] for l in no_periodo if l["tipo"] == "entrada"), 2),
                                            debitos=round(sum(l["valor"] for l in no_periodo if l["tipo"] == "saida"), 2),
                                            pagadores_distintos=sum(l["tipo"] == "entrada" for l in no_periodo)),
                          contrapartes=[dict(conta_id=c, enviado=round(v, 2))
                                        for c, v in sorted(enviado.items(), key=lambda x: -x[1])],
                          descricao=DESCRICOES_COAF[papel]))
        return True

    def pessoa():
        nome = f"{r.choice(PRIMEIROS_F + PRIMEIROS_M)} {' '.join(r.sample(SOBRENOMES, 2))}"
        nome = nome.upper().translate(str.maketrans("ÁÂÃÉÊÍÓÔÕÚÇ", "AAAEEIOOOUC"))
        while True:
            cpf = f"***.{r.randint(100, 999)}.{r.randint(100, 999)}-**"
            if cpf not in m.cpfs_usados:
                m.cpfs_usados.add(cpf)
                return nome, cpf

    for rid in sorted(m.redes):
        rede = m.redes[rid]
        comunicadas = [cid for cid in sorted(rede["contas"])
                       if r.random() < (0.6 if rid == "R-1" else 0.5)
                       and comunicar(cid, "laranja", m.lancamentos[cid], m.contas[cid]["titular_nome"],
                                     m.contas[cid]["titular_cpf_mascarado"])]
        if rid == "R-1" and not comunicadas:
            cid = max(rede["contas"], key=lambda c: len(m.lancamentos[c]))
            assert comunicar(cid, "laranja", m.lancamentos[cid], m.contas[cid]["titular_nome"],
                             m.contas[cid]["titular_cpf_mascarado"])
        if rid == "R-1":
            # A conta que recebeu o Pix da Ana (a chave que os BOs dela citam) está sempre no histórico: sem ela,
            # o pedido de RIF da rede da Ana volta "nada encontrado". Sorteio à parte, para as outras não mudarem.
            cid = next(v["conta"] for v in m.vitimas if v.get("fixa") == "ana")
            if cid not in comunicadas:
                assert comunicar(cid, "laranja", m.lancamentos[cid], m.contas[cid]["titular_nome"],
                                 m.contas[cid]["titular_cpf_mascarado"], r=random.Random(SEMENTE + 4))
        central = rede["conta_central"]
        recebido = [dict(l, tipo="entrada", contraparte=cid) for cid in rede["contas"] for l in m.lancamentos[cid]
                    if l["tipo"] == "saida" and l["contraparte"] == central]
        if rid == "R-1" or r.random() < 0.5:
            nome, cpf = pessoa()
            n = len(saida)
            if comunicar(central, "central", recebido, nome, cpf):
                c = saida[n]
                origens = {l["contraparte"] for l in recebido
                           if c["movimentacao"]["periodo"][0] <= l["em"].date().isoformat() <= c["movimentacao"]["periodo"][1]}
                c["movimentacao"]["pagadores_distintos"] = len(origens)
                c["movimentacao"]["debitos"] = round(c["movimentacao"]["creditos"] * r.uniform(0.95, 0.99), 2)
    for cid in sorted(c for c, conta in m.contas.items() if conta["papel"] == "solto"):
        if r.random() < 0.15:
            comunicar(cid, "solto", m.lancamentos[cid], m.contas[cid]["titular_nome"], m.contas[cid]["titular_cpf_mascarado"])
    centrais = {rede["conta_central"] for rede in m.redes.values()}
    for _ in range(3):
        while True:
            cod = r.choice(COD_BANCOS)
            cid = f"{cod}-{r.randint(1, 30):04d}-{r.randint(10000, 999999):07d}-{r.randint(0, 9)}"
            if cid not in m.contas and cid not in centrais:
                break
        nome, cpf = pessoa()
        ini = date(2026, 9, 1) + timedelta(days=r.randint(0, 50))
        fim = ini + timedelta(days=r.randint(10, 30))
        creditos = float(r.randint(30, 90) * 1000)
        destino = f"{r.choice(COD_BANCOS)}-{r.randint(1, 30):04d}-{r.randint(10000, 999999):07d}-{r.randint(0, 9)}"
        saida.append(dict(banco=cod, comunicada_em=min(fim + timedelta(days=r.randint(2, 20)), hoje).isoformat(),
                          tipo="suspeita", conta_id=cid, titular_nome=nome, titular_cpf_mascarado=cpf,
                          chaves_pix=chaves_da_conta(cid),
                          movimentacao=dict(periodo=[ini.isoformat(), fim.isoformat()], creditos=creditos,
                                            debitos=round(creditos - r.randint(1, 9) * 100, 2),
                                            pagadores_distintos=r.randint(1, 4)),
                          contrapartes=[dict(conta_id=destino, enviado=round(creditos - r.randint(1, 9) * 100, 2))],
                          descricao=DESCRICOES_COAF["ruido"]))
    saida.sort(key=lambda c: (c["comunicada_em"], c["conta_id"]))
    contador = {}
    for c in saida:
        contador[c["banco"]] = contador.get(c["banco"], 0) + 1
        c["id"] = f"COM-{c['banco']}-{contador[c['banco']]:04d}"
    return [dict(id=c.pop("id"), **c) for c in saida]


def contas_publicas(m: Mundo) -> list[dict]:
    campos = ["conta_id", "banco", "aberta_em", "titular_nome", "titular_cpf_mascarado", "chaves_pix",
              "pagadores_distintos_30d", "repasse_mediano_min", "saldo_atual", "notificacoes_recebidas", "marcacoes_fraude"]
    return [{k: c[k] for k in campos} for c in sorted(m.contas.values(), key=lambda c: c["conta_id"])]


def extratos(m: Mundo) -> list[dict]:
    saida = []
    for cid in sorted(m.contas):
        saida.append(dict(conta_id=cid, lancamentos=[dict(l, em=l["em"].strftime("%Y-%m-%dT%H:%M")) for l in m.lancamentos[cid]]))
    return saida


def para_json(m: Mundo) -> dict:
    def conv(x):
        if isinstance(x, (datetime, date)):
            return x.isoformat()
        raise TypeError(type(x))
    return json.loads(json.dumps(dict(semente=SEMENTE, data_referencia=DATA_REFERENCIA.isoformat(),
                                      redes=m.redes, contas=m.contas, vitimas=m.vitimas, lote_novo=m.lote),
                                 default=conv, ensure_ascii=False))


def escrever_jsonl(caminho: Path, regs):
    caminho.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in regs), encoding="utf-8")


def escrever_json(caminho: Path, obj):
    caminho.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main():
    m = Mundo().montar()
    SAIDA.mkdir(parents=True, exist_ok=True)
    if FICHAS.exists():
        shutil.rmtree(FICHAS)
    FICHAS.mkdir(parents=True)
    escrever_json(SAIDA / "mundo.json", para_json(m))
    escrever_jsonl(SAIDA / "contestacoes_sem_texto.jsonl", contestacoes_sem_texto(m))
    for f in fichas(m):
        escrever_json(FICHAS / f"{f['id']}.json", f)
    escrever_jsonl(DADOS / "contas.jsonl", contas_publicas(m))
    escrever_jsonl(DADOS / "extratos.jsonl", extratos(m))
    escrever_json(DADOS / "gabarito.json", gabarito(m))
    escrever_json(DADOS / "lote_novo.json", m.lote)
    escrever_jsonl(DADOS / "coaf_comunicacoes.jsonl", comunicacoes_coaf(m))
    resumo(m)


def resumo(m: Mundo):
    vs = m.vitimas
    bos = sum(v["tem_bo"] for v in vs)
    meds = sum(v["tem_med"] for v in vs)
    ambos = sum(v["tem_bo"] and v["tem_med"] for v in vs)
    soltos_bo = sum(v["tem_bo"] and v["rede"] is None for v in vs)
    print(f"vítimas: {len(vs)} | BOs: {bos} | contestações: {meds} | com os dois: {ambos}")
    print(f"BOs soltos: {soltos_bo} ({soltos_bo / bos:.0%}) | contas: {len(m.contas)} | lote novo: {len(m.lote)}")
    for rid, r in m.redes.items():
        rv = [v for v in vs if v["rede"] == rid]
        print(f"  {rid} {r['golpe']}: {len(rv)} vítimas, {sum(v['tem_bo'] for v in rv)} BOs, "
              f"{sum(v['tem_med'] for v in rv)} contestações, {len(r['contas'])} contas, "
              f"R$ {sum(v['valor'] for v in rv if v['tem_bo']):,.0f} nos BOs")


if __name__ == "__main__":
    main()
