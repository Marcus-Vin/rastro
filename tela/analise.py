"""Analisar no grafo e ver um BO por inteiro.

"Analisar no grafo" (um bloco da página Investigação): o investigador informa uma chave Pix, uma conta, um CPF do meio ou um BO, e o
agente do P2 diz o que o grafo já sabe. A IA só consulta; o código confere cada afirmação, e a
recusada fica na tela, marcada como não confirmada, com o motivo. Nada aqui liga BO nem junta rede.

"Ver um BO": o relato e os anexos com cada dado lido grifado, a rede, as ligações e as travas.
O texto do BO e o texto da IA são dados não confiáveis: tudo passa por html.escape.
"""

import html
import json
import re

import streamlit as st

from tela import dados, estado, grafo_vivo, motor, nav
from tela.visual import chip, chips, destacar, fontes_do_bo, mostrar_leitura, topo

TIPOS = {"Chave Pix": "chave", "Conta": "conta", "CPF do meio": "cpf", "BO": "bo"}
DICA = {"chave": "telefone, e-mail ou chave aleatória", "conta": "ex.: AUR-0001-0045123-9", "cpf": "ex.: 123.456"}
NOME_DO_ACHADO = {"mesma_rede": ("mesma rede", "ok"), "citado_em": ("citado em BOs", "neutro"),
                  "trava": ("o grafo não juntou", "perigo"), "generico": ("dado genérico", "neutro"),
                  "parecido": ("relato parecido", "alerta"), "sem_contexto": ("sem contexto", "neutro")}
NOME_DA_TRAVA = {"homonimo": "homônimo", "vizinha": "chave vizinha", "generico": "dado genérico"}
BO_NOVO = dados.RAIZ / "rastro" / "policia" / "teste" / "bo_novo_agente.json"
ROTULO_BO_NOVO = "BO novo de exemplo (ainda fora do grafo)"
EXEMPLOS = [("Chave 83991234567", "Chave Pix", "83991234567"), ("CPF do meio 123.456", "CPF do meio", "123.456"),
            ("BO novo com a chave de uma rede", "BO", ROTULO_BO_NOVO)]
_ID_BO = re.compile(r"BO-[\w-]+")
ESTILO = """<style>
.rs-achado {border:1px solid #d9d7cd; border-radius:6px; padding:10px 14px; margin:0 0 10px; background:#fffdf8;}
.rs-achado.recusado {background:#faf3f1; border-color:#ecc3bb;}
.rs-achado p {margin:6px 0 4px;}
.rs-achado .rotulo {font-size:.72rem; letter-spacing:.04em; text-transform:uppercase; color:#6b695f; margin:10px 0 2px;}
.rs-achado.recusado .motivo {color:#8a1c12; font-weight:600; margin:0 0 2px;}
.rs-achado.recusado p.afirmacao {color:#4a4943; border-left:3px solid #ecc3bb; padding-left:10px; margin:0 0 4px;}
.rs-achado .motivo {color:#8a1c12; font-size:.95rem;}
.rs-achado .tecnico {font-size:.8rem; color:#6b695f;}
.rs-achado .evid {font-family:'Geist Mono', ui-monospace, monospace; font-size:.8rem; color:#4a4943;}
</style>"""


def _bo_novo() -> dict | None:
    try:
        return json.loads(BO_NOVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _opcoes_de_bo() -> list[str]:
    return ([ROTULO_BO_NOVO] if _bo_novo() else []) + sorted(st.session_state.bos)


def _preencher(tipo: str, valor: str):
    ss = st.session_state
    ss.an_tipo = tipo
    ss["an_bo" if tipo == "BO" else "an_valor"] = valor
    ss._an_rodar = True


def _entrada() -> dict | None:
    ss = st.session_state
    tipo = TIPOS[ss.get("an_tipo", "Chave Pix")]
    if tipo != "bo":
        valor = (ss.get("an_valor") or "").strip()
        return {"tipo": tipo, "valor": valor} if valor else None
    escolhido = ss.get("an_bo")
    bo = _bo_novo() if escolhido == ROTULO_BO_NOVO else ss.bos.get(escolhido)
    return {"tipo": "bo", "valor": bo} if bo else None


def _analisar(entrada: dict, ao_vivo: bool):
    ss = st.session_state
    textos = {i: ss.bos[i]["texto"] for i in ss.lidos if i in ss.bos}
    resultado = {"saida": None, "erro": "", "sem_gravacao": False, "ao_vivo": ao_vivo}
    try:
        resultado["saida"] = motor.analisar_no_grafo(entrada, ss.lidos, ss.redes, ss.travas, textos, ao_vivo=ao_vivo)
    except motor.SemGravacao:
        resultado["sem_gravacao"] = True
    except Exception as erro:  # entrada fora do formato, agente ausente, API fora do ar
        resultado["erro"] = str(erro) or type(erro).__name__
    ss.analise = resultado
    saida = resultado["saida"]
    if saida:
        aceitos = sum(1 for a in saida["achados"] if a["aceito"])
        motor.registrar("policia", "analise_no_grafo",
                        f"{saida['entrada']['tipo']} {saida['entrada']['valor']}: {aceitos} achados aceitos, "
                        f"{len(saida['achados']) - aceitos} recusados pelo código")


def painel():
    """O bloco de análise, desenhado dentro da página Investigação."""
    ss = st.session_state
    st.markdown(ESTILO, unsafe_allow_html=True)
    st.markdown("##### Analisar no grafo")
    st.caption("O que os BOs já lidos sabem sobre uma chave Pix, uma conta, um CPF ou um BO. "
               "A IA consulta o grafo; o código confere cada afirmação.")
    if not motor.tem_agente():
        st.info("O agente do grafo (rastro.policia.agente) não está instalado nesta cópia.")
        return
    if estado.pendentes():
        st.caption(f"{len(estado.pendentes())} BOs do lote de hoje ainda não foram lidos: o grafo consultado é o que "
                   "está na tela agora, sem eles.")

    st.caption("Consultas de demonstração, já gravadas para o grafo com o lote lido:")
    for coluna, (rotulo, tipo, valor) in zip(st.columns(len(EXEMPLOS)), EXEMPLOS):
        coluna.button(rotulo, key=f"an_ex_{tipo}", on_click=_preencher, args=(tipo, valor), width="stretch")

    c_tipo, c_valor, c_vivo = st.columns([1, 2.4, 1.2], vertical_alignment="bottom")
    tipo = TIPOS[c_tipo.selectbox("Ponto de partida", list(TIPOS), key="an_tipo")]
    if tipo == "bo":
        c_valor.selectbox("BO", _opcoes_de_bo(), key="an_bo")
    else:
        c_valor.text_input("Valor", key="an_valor", placeholder=DICA[tipo])
    tem_chave = motor.tem_chave()
    ao_vivo = c_vivo.toggle("IA ao vivo", key="an_vivo", disabled=not tem_chave,
                            help="Desligado, usa só respostas gravadas. Ligado, chama a IA e grava a resposta."
                            if tem_chave else "Sem ANTHROPIC_API_KEY no .env: só respostas gravadas.")
    clicou = st.button("Analisar", type="primary", key="an_rodar")
    if clicou or ss.pop("_an_rodar", False):
        entrada = _entrada()
        if not entrada:
            ss.analise = None  # o resultado da consulta anterior não fica na tela como se fosse deste valor
            st.warning("Informe o valor a analisar.")
        else:
            with st.spinner("Consultando o grafo..."):
                _analisar(entrada, bool(ao_vivo and tem_chave))

    if ss.get("analise"):
        _resultado(ss.analise)


def _abrir_bo(bid: str):
    st.session_state.bo_aberto = bid
    nav.ir_depois("bo")


# O motivo que o código devolve, dito para quem investiga. Motivo fora da lista aparece como veio.
MOTIVO_CLARO = {
    "evidência não veio do grafo": "A IA citou um dado que nenhuma consulta ao grafo devolveu nesta análise.",
    "homônimo: CPF do meio diferente": "Os nomes são iguais, mas o CPF do meio é diferente: são pessoas distintas.",
    "dado genérico não liga": "O dado é genérico (um 0800, por exemplo): muitos BOs o citam, então ele não liga ninguém.",
    "achado sem evidência": "A IA não apontou nenhum BO, rede ou dado que sustente a afirmação.",
    "achado malformado": "A resposta da IA veio fora do formato combinado e não pôde ser conferida.",
    "tipo de achado desconhecido": "A IA usou um tipo de achado que não existe.",
    "mesma_rede sem rede do grafo nas evidências": "A IA disse que é da mesma rede, mas não apontou nenhuma rede do grafo.",
    "mesma_rede sem identificador da rede citado pela entrada; nome igual não basta":
        "O que foi consultado não traz chave Pix, conta, telefone nem código do Pix que algum BO dessa rede "
        "cite. Nome igual não basta para dizer que é da mesma rede.",
    "BO citado não está na rede da evidência": "O BO que a IA citou não faz parte da rede que ela apontou.",
    "BO citado não traz o identificador nem o CPF da evidência": "O BO que a IA citou não traz o dado que ela apontou.",
    "CPF não sustenta ligação; o tipo para CPF é citado_em":
        "Os 6 dígitos do meio do CPF não bastam para ligar a uma rede. O que dá para afirmar é só em quais BOs eles aparecem.",
    "nomes incompatíveis: não dá para afirmar que é a mesma pessoa":
        "Os nomes não batem: não dá para afirmar que é a mesma pessoa.",
    "par sem score de semelhança nesta conversa": "A IA disse que os relatos são parecidos, mas não mediu a semelhança nesta análise.",
    "trava não consta no grafo": "A IA citou uma trava que o grafo não tem.",
    "o dado não consta como genérico no grafo": "A IA chamou o dado de genérico, mas o grafo não o trata assim.",
    "o grafo tem contexto para esta entrada": "A IA disse que não achou nada, mas o grafo tem informação sobre o que foi consultado.",
}


def _achado(a: dict) -> str:
    nome, cor = NOME_DO_ACHADO.get(a["tipo"], (a["tipo"] or "achado", "neutro"))
    recusado = not a["aceito"]
    partes = [f'<div class="rs-achado{" recusado" if recusado else ""}">', chip(nome, cor),
              chip("recusado pelo código", "perigo") if recusado else chip("conferido", "ok")]
    afirmacao = f'<p class="afirmacao">{html.escape(a["afirmacao"])}</p>'
    motivo = a.get("motivo") or ""
    if recusado:
        claro = MOTIVO_CLARO.get(motivo)
        partes += ['<div class="rotulo">Por que não vale</div>',
                   f'<div class="motivo">{html.escape(claro or motivo or "O código não confirmou esta afirmação no grafo.")}</div>']
        if claro:
            partes.append(f'<div class="tecnico">Regra da conferência: {html.escape(motivo)}</div>')
        partes += ['<div class="rotulo">O que a IA afirmou (não confirmado)</div>', afirmacao]
    else:
        partes.append(afirmacao)
        if motivo:
            partes.append(f'<div class="motivo">Observação: {html.escape(motivo)}</div>')
    if a["evidencias"]:
        rotulo = "Evidências que a IA citou" if recusado else "Evidências"
        partes.append(f'<div class="evid">{rotulo}: ' + html.escape(" · ".join(a["evidencias"])) + "</div>")
    return "".join(partes) + "</div>"


def _resultado(r: dict):
    ss = st.session_state
    if r["sem_gravacao"]:
        st.warning("Esta consulta ainda não tem resposta gravada para o grafo que está na tela. "
                   + ("Ligue “IA ao vivo” para perguntar agora." if motor.tem_chave() else
                      "Para perguntar ao vivo, coloque a ANTHROPIC_API_KEY no .env.")
                   + (" As consultas de demonstração valem depois de ler o lote de hoje." if estado.pendentes() else ""))
        return
    if r["erro"]:
        st.error(f"Não deu para analisar: {r['erro']}")
        return
    saida = r["saida"]
    entrada, achados = saida["entrada"], saida["achados"]
    aceitos = [a for a in achados if a["aceito"]]
    chips(chip(entrada.get("identificador") or str(entrada["valor"]), "azul"),
          chip("IA ao vivo" if r["ao_vivo"] else "resposta gravada"),
          chip(f"{saida['turnos']} turnos de consulta"))
    if saida.get("aviso"):
        st.warning(saida["aviso"])
    c1, c2, c3 = st.columns(3)
    c1.metric("Achados conferidos", len(aceitos))
    c2.metric("Recusados pelo código", len(achados) - len(aceitos),
              help="A IA afirmou, mas o grafo não sustenta. Fica à mostra, marcado como não confirmado, com o motivo.")
    c3.metric("Sugestões ao investigador", len(saida["sugestoes"]),
              help="Relato parecido: é só para olhar. Não liga BO nem junta rede.")
    if not achados:
        st.info("A IA não concluiu nada sobre este ponto de partida.")
    for a in achados:
        st.markdown(_achado(a), unsafe_allow_html=True)
    for s in saida["sugestoes"]:
        st.markdown(f'<div class="rs-pista"><span class="rs-tag rs-alerta">mesmo roteiro: só sugestão</span>'
                    f'<b>{html.escape(s["a"])} e {html.escape(s["b"])}</b>'
                    f'<span>{html.escape(s["motivo"])}</span></div>', unsafe_allow_html=True)

    citados = list(dict.fromkeys(e for a in achados for e in a["evidencias"]))
    bos = [e for e in citados if _ID_BO.fullmatch(e) and e in ss.bos]
    if bos:
        st.caption("Abrir um BO citado:")
        for inicio in range(0, len(bos), 6):
            for coluna, bid in zip(st.columns(6), bos[inicio:inicio + 6]):
                coluna.button(bid, key=f"an_ver_{bid}", on_click=_abrir_bo, args=(bid,), width="stretch")
    redes = [g["grupo_id"] for g in ss.redes]
    rede = next((e for a in aceitos for e in a["evidencias"] if e in redes), None)
    do_grafo = [e for a in aceitos for e in a["evidencias"]]
    if rede or any(e in ss.lidos for e in do_grafo):
        titulo = f"Rede {html.escape(rede)}" if rede else "O grafo"
        st.markdown(f"##### {titulo}, com o que a análise citou em destaque")
        grafo_vivo.mostrar(foco=rede, altura=480, citados=do_grafo, sugestoes=saida["sugestoes"])


# ---------------- Ver um BO ----------------

def _analisar_este(bid: str):
    _preencher("BO", bid)
    nav.ir_depois("entrada")


def bo():
    ss = st.session_state
    topo("Ver um BO", "O relato e os anexos, com cada dado lido grifado no texto, e onde o BO está no grafo.")
    todos = sorted(ss.bos)
    if not todos:
        st.info("Nenhum BO carregado.")
        return
    aberto = ss.pop("bo_aberto", None)
    if aberto in ss.bos:
        ss.ver_bo = aberto
    bid = st.selectbox("BO", todos, key="ver_bo")
    registro, item = ss.bos[bid], ss.lidos.get(bid)
    situacao, cor = estado.destino(bid)
    chips(chip(bid, "azul"), chip(registro.get("delegacia") or "delegacia não informada"),
          chip(str(registro.get("registrado_em", ""))[:10] or "sem data"), chip(situacao, cor))
    if motor.tem_agente():
        st.button("Analisar este BO no grafo", key="bo_analisar", on_click=_analisar_este, args=(bid,))
    if not item:
        st.caption("Este BO ainda não foi lido: o texto aparece sem grifo.")
    mostrar_leitura(fontes_do_bo(registro), item)

    g = estado.rede_de(bid)
    ligacoes = [lig for lig in (g or {}).get("ligacoes", []) if bid in (lig["a"], lig["b"])]
    travas = [t for t in ss.travas if bid in (t["a"], t["b"])]
    if ligacoes:
        st.markdown(f"##### Ligações deste BO na rede {html.escape(g['grupo_id'])}")
        for lig in ligacoes:
            _par(lig, ("mesmo dado", "ok") if lig["tipo"] == "certa" else ("provável", "alerta"))
    if travas:
        st.markdown("##### O que o Rastro viu e não juntou")
        for t in travas:
            _par(t, ("só sugestão ao investigador", "neutro") if t["tipo"] == "jeito" else (f"barrado: {NOME_DA_TRAVA.get(t['tipo'], t['tipo'])}", "perigo"))
    if item and not ligacoes and not travas:
        st.caption("Nenhuma ligação e nenhuma trava para este BO.")


def _par(par: dict, tipo: tuple[str, str]):
    outro = par["b"] if par["a"] == st.session_state.get("ver_bo") else par["a"]
    with st.container(border=True):
        esq, dir_ = st.columns([4, 1], vertical_alignment="center")
        with esq:
            chips(chip(tipo[0], tipo[1]), chip(f"{par['a']} e {par['b']}"))
        if outro in st.session_state.bos:
            dir_.button(f"Abrir {outro}", key=f"bo_ir_{par['a']}_{par['b']}_{par['tipo']}", on_click=_abrir_bo, args=(outro,))
        st.markdown(html.escape(par.get("motivo", "")))
        for coluna, quem, trecho in zip(st.columns(2), (par["a"], par["b"]), par.get("trechos") or ["", ""]):
            coluna.caption(quem)
            coluna.markdown(destacar(trecho, []), unsafe_allow_html=True)
