"""Páginas da polícia: BOs do dia, redes, dossiê e pedidos (para consultar; o processo fica na Investigação)."""

import html

import streamlit as st

from tela import dados, estado, grafo_vivo, guia, motor, nav
from tela.visual import chip, chips, destacar, fontes_do_bo, grafo_dinheiro, grafo_rede, mostrar_leitura, reais, selo, topo


def _preencher_exemplo():
    st.session_state["novo_texto"] = dados.ao_vivo_exemplo().get("texto", "")


def _abrir_rede(gid: str):
    st.session_state.rede_aberta = gid
    st.session_state.aba_dossie = "Mapa"
    nav.ir_depois("dossie")


# ---------------- Caixa de entrada ----------------

def caixa_entrada():
    """Consulta: os BOs do dia, o que a IA leu em cada um e o BO escrito na hora."""
    ss = st.session_state
    topo("BOs do dia", "BOs de golpe que chegaram hoje.")
    aviso_de_registro()

    pend = estado.pendentes()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("BOs no histórico", len(ss.lidos) - len(ss.lidos_hoje))
    c2.metric("Chegaram hoje", len(ss.lote))
    c3.metric("Aguardando leitura", len(pend))
    c4.metric("Redes abertas", len(ss.redes))

    tit, chave = st.columns([4, 1], vertical_alignment="bottom")
    tit.markdown("#### Lote de hoje")
    interruptor_ia(chave)
    botao_rodar()
    lote_lista()
    botoes_das_redes()
    if any(b in ss.lidos for b in ss.lote):
        with st.expander("Ver o que a IA leu e o código conferiu em cada BO"):
            leitura_dos_bos()
    resultado_bos_seus()
    with st.expander("Testar com um BO seu"):
        testar_bo_seu()


def aviso_de_registro():
    registrado = st.session_state.pop("aviso_registro", None)
    if registrado:
        st.success(registrado)


def interruptor_ia(onde):
    tem_chave = motor.tem_chave()
    onde.toggle("IA ao vivo", key="ao_vivo", disabled=not tem_chave,
                help="Lê os BOs novos chamando a API agora." if tem_chave
                else "Sem chave da API no .env: usa as leituras gravadas.")


def botao_rodar():
    """Lê os BOs que entraram depois do lote de hoje (o lote em si, quem lê é o guia)."""
    pend = estado.pendentes()
    if pend and guia.atual() > 0:
        if st.button(f"Rodar o Rastro nos {len(pend)} BOs novos", type="primary", key="rodar_novos"):
            with st.status("O Rastro está lendo os BOs novos...", expanded=False) as status:
                estado.processar_lote(bool(st.session_state.get("ao_vivo")), st.write)
                status.update(label="Lote lido.", state="complete", expanded=False)
            estado.avisar(estado.resumo_do_lote())
            st.rerun()


def lote_lista():
    ss = st.session_state
    linhas = []
    for bid in ss.lote:
        bo = ss.bos[bid]
        texto_destino, tipo = estado.destino(bid)
        data = "/".join(reversed(bo["registrado_em"][:10].split("-")))
        marca = chip("BO da Ana", "alerta") if bid == estado.ANA else ""
        linhas.append(
            f'<div class="rs-lote-l{" ana" if bid == estado.ANA else ""}"><div class="rs-lote-t">'
            f'<div class="rs-lote-cab"><b>{html.escape(bid)}</b><span>{html.escape(bo["delegacia"])} · {data}</span>'
            f'{marca}</div><p>{html.escape(bo["texto"])}</p></div>{chip(texto_destino, tipo)}</div>')
    st.markdown(f'<div class="rs-lote">{"".join(linhas)}</div>', unsafe_allow_html=True)


def botoes_das_redes():
    ss = st.session_state
    redes_do_lote = []
    for bid in ss.lote:
        g = estado.rede_de(bid)
        if g and g["grupo_id"] not in redes_do_lote:
            redes_do_lote.append(g["grupo_id"])
    if redes_do_lote:
        cols = st.columns(4)
        for k, gid in enumerate(redes_do_lote[:4]):
            cols[k].button(f"Abrir a rede {gid}", key=f"abrir_{gid}", on_click=_abrir_rede, args=(gid,),
                           width="stretch")


def leitura_dos_bos():
    ss = st.session_state
    lidos = [b for b in ss.lote if b in ss.lidos]
    if lidos:
        escolhido = st.selectbox("BO", lidos, label_visibility="collapsed", key="ver_leitura")
        mostrar_leitura(fontes_do_bo(ss.bos[escolhido]), ss.lidos[escolhido])


def resultado_bos_seus():
    """Depois da leitura, diz em uma caixa se cada BO escrito na hora entrou numa rede, e por quê."""
    ss = st.session_state
    for bid in [b for b in ss.lote if b.startswith("BO-N")]:
        if bid in ss.erros:
            st.error(f"{bid}: não deu para ler ({ss.erros[bid]})")
            continue
        item = ss.lidos.get(bid)
        if not item:
            continue
        g = estado.rede_de(bid)
        with st.container(border=True):
            if g:
                r = estado.resumo(g)
                st.markdown(f"**{bid} entrou na Rede {g['grupo_id']}**, que agora tem **{r['vitimas']} vítimas** "
                            f"e {reais(r['prejuizo'])} de prejuízo somado. Por quê:")
                linhas = []
                for lig in g.get("ligacoes", []):
                    if bid not in (lig["a"], lig["b"]):
                        continue
                    outro = lig["b"] if lig["a"] == bid else lig["a"]
                    forca = "ligação certa" if lig.get("tipo") == "certa" else "ligação provável, para o investigador conferir"
                    linhas.append(f"- {lig['motivo']}, igual ao {outro} ({forca})")
                st.markdown("\n".join(linhas))
                st.button("Abrir o dossiê da rede", key=f"dossie_seu_{bid}", type="primary",
                          on_click=_abrir_rede, args=(g["grupo_id"],))
            else:
                destinos = sorted(motor.identificadores(item))
                st.markdown(f"**{bid} ficou fora de rede:** nenhum destino em comum com os {len(ss.lidos) - 1} BOs já lidos.")
                if destinos:
                    st.caption("Destinos que a IA tirou do relato e o código conferiu: "
                               + ", ".join(d.split(":", 1)[1] for d in destinos))
                else:
                    st.caption("A IA não achou no relato chave Pix nem conta do golpista que o código pudesse conferir.")


def testar_bo_seu():
    ss = st.session_state
    st.caption("Escreva um relato com a chave Pix ou a conta para onde o dinheiro foi. Se o destino aparecer em outro BO, "
               "o Rastro liga o seu à rede e mostra o motivo. A rede da Ana usa, por exemplo, o Pix (83) 99123-4567 "
               "e o e-mail motosjp.vendas@exemplo.com.")
    st.text_area("Relato da vítima", key="novo_texto", height=120, label_visibility="collapsed",
                 placeholder="Ex.: comprei uma moto pela internet e mandei o Pix para a chave ...")
    cols = st.columns([2, 2, 3], vertical_alignment="bottom")
    delegacia = cols[2].text_input("Delegacia", value="Plantão", key="nova_delegacia")
    if dados.modo() == "exemplo":
        cols[1].button("Usar um relato de exemplo", on_click=_preencher_exemplo, width="stretch")
    if not motor.tem_chave():
        st.caption("Sem chave da API, só o relato de exemplo é lido. Para ler o seu, coloque a ANTHROPIC_API_KEY no .env.")
    if cols[0].button("Registrar o BO", type="primary", width="stretch", key="registrar_bo"):
        texto = ss.get("novo_texto", "").strip()
        if len(texto) < 20:
            st.warning("Escreva o relato com pelo menos uma frase.")
        else:
            bid = estado.novo_bo(texto, delegacia)
            motor.registrar("policia", "bo_registrado", f"{bid} entrou no lote de hoje")
            ss.aviso_registro = f"{bid} entrou no lote de hoje. Rode o Rastro para ler."
            st.rerun()


# ---------------- Redes ----------------

def redes():
    ss = st.session_state
    topo("Redes", "Casos ligados pelas mesmas contas e chaves.")
    if not ss.redes:
        st.info("Nenhuma rede ainda. Rode o Rastro no lote, na página Investigação.")
        return
    for g in estado.redes_ordenadas():
        r = estado.resumo(g)
        with st.container(border=True):
            cols = st.columns([4, 1], vertical_alignment="center")
            cols[0].markdown(f"### Rede {g['grupo_id']}")
            partes = [chip(f"{r['vitimas']} vítimas"), chip(reais(r["prejuizo"])), chip(f"{r['contas']} contas")]
            if estado.ANA in g["itens"]:
                partes.append(chip("inclui o BO da Ana", "alerta"))
            if r["hoje"]:
                partes.append(chip(f"+{len(r['hoje'])} BOs de hoje", "ok"))
            status_rif = ss.rifs.get(g["grupo_id"], {}).get("status")
            if status_rif == "rif":
                partes.append(chip("RIF recebido", "azul"))
            elif status_rif == "nada_encontrado":
                partes.append(chip("COAF: nada encontrado"))
            cols[0].markdown(" ".join(partes), unsafe_allow_html=True)
            cols[1].button("Abrir dossiê", key=f"dossie_{g['grupo_id']}", type="primary", width="stretch",
                           on_click=_abrir_rede, args=(g["grupo_id"],))
    soltos = [i for i in ss.lidos if i.startswith("BO-") and not estado.rede_de(i)]
    st.caption(f"{len(soltos)} BOs fora de rede.")


# ---------------- Dossiê ----------------

ABAS = ["Mapa", "Ligações e travas", "Vítimas (BOs)", guia.ABA_RIF, guia.ABA_PEDIDO]


def dossie():
    ss = st.session_state
    if not ss.redes:
        topo("Dossiê da rede")
        st.info("Nenhuma rede ainda. Rode o Rastro no lote, na página Investigação.")
        return
    ordem = [g["grupo_id"] for g in estado.redes_ordenadas()]
    padrao = estado.rede_de(estado.ANA)
    atual = ss.rede_aberta if ss.rede_aberta in ordem else (padrao["grupo_id"] if padrao else ordem[0])
    g = next(x for x in ss.redes if x["grupo_id"] == atual)
    r = estado.resumo(g)
    cab, escolha = st.columns([4, 1], vertical_alignment="bottom")
    with cab:
        topo(f"Dossiê da rede {atual}", "Cada ligação aponta o trecho de onde saiu.")
    if len(ordem) > 1:
        gid = escolha.selectbox("Rede", ordem, index=ordem.index(atual))
        if gid != atual:
            ss.rede_aberta = gid
            st.rerun()
    ss.rede_aberta = atual
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Vítimas", r["vitimas"])
    c2.metric("Prejuízo somado", reais(r["prejuizo"]))
    c3.metric("Contas citadas", r["contas"])
    c4.metric("Ligações", len(g.get("ligacoes", [])))

    if ss.get("aba_dossie") not in ABAS:
        ss.aba_dossie = "Mapa"
    abas = st.tabs(ABAS, key="aba_dossie", on_change="rerun")
    with abas[0]:
        grafo_vivo.mostrar(foco=atual, altura=520)
        with st.expander("Ver como diagrama"):
            st.graphviz_chart(grafo_rede(g, ss.lidos, ss.bos, ss.travas), width="content")
    with abas[1]:
        _ligacoes(g)
    with abas[2]:
        bos_da_rede = [i for i in g["itens"] if i in ss.bos]
        escolhido = st.selectbox("BO", bos_da_rede,
                                 index=bos_da_rede.index(estado.ANA) if estado.ANA in bos_da_rede else 0)
        mostrar_leitura(fontes_do_bo(ss.bos[escolhido]), ss.lidos.get(escolhido))
    with abas[3]:
        _rif(g)
    with abas[4]:
        _pedido(g)


def _par_de_trechos(a: str, b: str, trechos: list[str]):
    cols = st.columns(2)
    for col, bid, trecho in zip(cols, (a, b), trechos or ["", ""]):
        col.caption(bid)
        col.markdown(destacar(trecho, []), unsafe_allow_html=True)


def _ligacoes(g: dict):
    ss = st.session_state
    st.markdown("##### Por que estes casos estão juntos")
    for lig in g.get("ligacoes", []):
        tipo = {"certa": ("mesmo dado", "ok"), "provavel": ("provável", "alerta")}.get(lig["tipo"], (lig["tipo"], "neutro"))
        with st.container(border=True):
            chips(chip(tipo[0], tipo[1]), chip(f"{lig['a']} e {lig['b']}"))
            st.markdown(lig["motivo"])
            _par_de_trechos(lig["a"], lig["b"], lig.get("trechos"))
    travas = [t for t in ss.travas if t["a"] in g["itens"] or t["b"] in g["itens"]]
    if travas:
        st.markdown("##### O que o Rastro viu e não juntou")
        for t in travas:
            tipo = ("só sugestão ao investigador", "neutro") if t["tipo"] == "jeito" else (f"barrado: {t['tipo']}", "perigo")
            with st.container(border=True):
                chips(chip(tipo[0], tipo[1]), chip(f"{t['a']} e {t['b']}"))
                st.markdown(t["motivo"])
                _par_de_trechos(t["a"], t["b"], t.get("trechos"))


def _ids_da_rede(g: dict) -> list[str]:
    ss = st.session_state
    return sorted({x for i in g["itens"] if i in ss.lidos for x in motor.identificadores(ss.lidos[i])})


def _pedido_sei(g: dict, procedimento: str, motivo: str) -> dict:
    ss = st.session_state
    return {"id": f"SEIC-{len(ss.pedidos_rif) + 1:04d}", "delegacia": "Delegacia de Repressão a Estelionato (fictícia)",
            "procedimento": {"tipo": "IP", "numero": procedimento}, "motivo": motivo, "alvos": _ids_da_rede(g),
            "medidas_anteriores": [i for i in g["itens"] if i.startswith("BO-") and i in ss.lidos]}


def pistas_do_rif(g: dict, rif: dict) -> list[dict]:
    """Contas que o RIF aponta e que nenhum BO da rede cita: viram pistas novas."""
    titulares = {c: e for e in rif["envolvidos"] for c in e["contas"]}
    return [{"conta": cp["conta_id"], "recebido": cp["recebido"], "titular": titulares.get(cp["conta_id"])}
            for cp in rif["contrapartes_principais"] if cp["conta_id"] not in g.get("contas", [])]


def _rif(g: dict):
    ss = st.session_state
    gid = g["grupo_id"]
    r = estado.resumo(g)
    selo()
    resp = ss.rifs.get(gid)
    if not resp or resp["status"] == "recusado":
        st.markdown("Os bancos já comunicaram as contas suspeitas ao COAF, e lá elas ficam paradas. Com a rede montada, "
                    "o pedido pelo SEI-C sai pronto: procedimento, motivo, os alvos e os BOs analisados antes. "
                    "O RIF não é a primeira medida da investigação: a rede vem antes.")
        esq, dir_ = st.columns([1, 3])
        proc_padrao, motivo_padrao = _padrao_rif(g)
        proc = esq.text_input("Procedimento", value=proc_padrao, key=f"proc_{gid}")
        motivo = dir_.text_input("Motivo", key=f"mot_{gid}", value=motivo_padrao)
        pedido = _pedido_sei(g, proc.strip(), motivo.strip())
        chips(*[chip(a) for a in pedido["alvos"]])
        st.caption(f"{len(pedido['alvos'])} alvos, todos da rede.")
        if resp:
            st.error(f"O COAF recusou o pedido: {resp['motivo']}.")
        st.button("Pedir o RIF ao COAF pelo SEI-C", type="primary", key=f"rif_{gid}", on_click=pedir_rif, args=(g,))
        return
    if resp["status"] == "nada_encontrado":
        st.info("O COAF não achou nada. O pedido ao juiz segue com as contas da rede.")
        return
    rif = resp["rif"]
    pistas = pistas_do_rif(g, rif)
    c1, c2, c3 = st.columns(3)
    c1.metric("Comunicações que estavam paradas", len(rif["comunicacoes"]))
    c2.metric("Pagadores distintos nas contas", rif["movimentacao"]["pagadores_distintos"])
    c3.metric("Pistas novas", len(pistas), help="Contas que o RIF aponta e que nenhum BO cita.")
    for pista in pistas:
        quem = pista["titular"]
        titular = f", titular {html.escape(quem['nome'])}" if quem else ""
        st.markdown(f'<div class="rs-pista"><span class="rs-tag rs-alerta">pista nova: veio do RIF</span>'
                    f'<b>{html.escape(pista["conta"])}</b><span>recebeu {reais(pista["recebido"])} das contas da rede'
                    f'{titular}. Nenhum BO cita esta conta.</span></div>', unsafe_allow_html=True)
    if gid not in ss.rif_aberto:
        st.button(f"Abrir o {rif['id']} (o acesso fica registrado)", key=f"abrir_rif_{gid}", on_click=_abrir_rif,
                  args=(gid, rif["id"]))
    else:
        _reforcos_do_rif(g, rif)
        _mostrar_rif(rif)
        st.button("Fechar o RIF", key=f"fechar_rif_{gid}", on_click=ss.rif_aberto.discard, args=(gid,))
    st.caption("Sigiloso: sem exportação, cada acesso vai para a auditoria.")


def _reforcos_do_rif(g: dict, rif: dict):
    """O que o RIF confirma do que os BOs já diziam e o que ele trava (consumidor do RIF, do P2)."""
    resumo = motor.resumo_do_rif(rif, g, st.session_state.lidos)
    if not resumo:
        return
    for no in resumo["reforcos"]:
        st.markdown(f'<div class="rs-pista"><span class="rs-tag rs-ok">reforço: o RIF confirma</span>'
                    f'<b>{html.escape(no["id"].split(":", 1)[1])}</b><span>já citado por {len(no["bos"])} BO(s) da rede: '
                    f'{html.escape(", ".join(no["bos"]))}.</span></div>', unsafe_allow_html=True)
    for pessoa in resumo["pessoas_reforco"]:
        nome = pessoa["id"].split(":", 1)[1].split("|")[0]
        st.markdown(f'<div class="rs-pista"><span class="rs-tag rs-ok">reforço: mesmo titular</span>'
                    f'<b>{html.escape(nome)}</b><span>nome e CPF do meio batem com {html.escape(", ".join(pessoa["bos"]))}.'
                    '</span></div>', unsafe_allow_html=True)
    for trava in resumo["travas"]:
        nome = trava["pessoa"].split(":", 1)[1].split("|")[0]
        st.markdown(f'<div class="rs-pista"><span class="rs-tag rs-perigo">barrado: homônimo</span>'
                    f'<b>{html.escape(nome)} × {html.escape(trava["bo"])}</b>'
                    f'<span>{html.escape(trava["motivo"])} O RIF não liga esta pessoa ao BO.</span></div>',
                    unsafe_allow_html=True)
    if any(f["hipotese"] for f in resumo["fluxos"]):
        st.caption("O caminho entre as contas é hipótese até o extrato: o RIF não diz de qual conta saiu cada valor.")


def _padrao_rif(g: dict) -> tuple[str, str]:
    r = estado.resumo(g)
    return (f"IP {g['grupo_id']}/2026", f"rede de golpe com {r['vitimas']} BOs ligados pelas mesmas contas e chaves "
                                         f"Pix, prejuízo somado de {reais(r['prejuizo'])}")


def pedir_rif(g: dict):
    """Manda o pedido de RIF pelo SEI-C (simulado), com o que está na tela ou com o texto padrão."""
    ss = st.session_state
    gid = g["grupo_id"]
    proc_padrao, motivo_padrao = _padrao_rif(g)
    proc = (ss.get(f"proc_{gid}") or proc_padrao).strip()
    motivo = (ss.get(f"mot_{gid}") or motivo_padrao).strip()
    pedido = _pedido_sei(g, proc, motivo)
    resposta = motor.pedir_rif(pedido)
    resposta["pedido"] = pedido
    ss.rifs[gid] = resposta
    rif_id = (resposta.get("rif") or {}).get("id")
    ss.pedidos_rif.append({"em": motor.agora(), "rede": gid, "pedido": pedido, "status": resposta["status"],
                           "rif_id": rif_id, "motivo": resposta.get("motivo", "")})
    motor.registrar("policia", "pedido_rif", f"{pedido['id']}: {len(pedido['alvos'])} alvos da rede {gid}")
    detalhe = {"rif": f"{rif_id} entregue", "nada_encontrado": "nada encontrado",
               "recusado": f"recusado: {resposta.get('motivo', '')}"}[resposta["status"]]
    motor.registrar("coaf", "resposta_rif", f"{pedido['id']}: {detalhe}")
    estado.avisar({"rif": f"{rif_id} recebido.",
                   "nada_encontrado": "O COAF não achou nada.",
                   "recusado": "O COAF recusou o pedido."}[resposta["status"]])


def _abrir_rif(gid: str, rif_id: str):
    st.session_state.rif_aberto.add(gid)
    motor.registrar("policia", "rif_aberto", f"{rif_id} aberto pelo(a) investigador(a) da rede {gid}")
    estado.avisar("Acesso ao RIF registrado.")


def _mostrar_rif(rif: dict):
    mov = rif["movimentacao"]
    with st.container(border=True, key="rif_doc"):
        st.markdown(f'<div class="rs-rif-aviso">{html.escape(rif["aviso"])}</div>', unsafe_allow_html=True)
        chips(chip(rif["id"], "azul"), chip(f"pedido {rif['pedido_id']}"), chip(f"produzido em {rif['produzido_em']}"),
              chip(rif["modalidade"]))
        st.markdown(f'<div class="rs-texto">{html.escape(rif["narrativa"])}</div>', unsafe_allow_html=True)
        st.markdown(f"**{mov['periodo'][0]} a {mov['periodo'][1]}:** entrou {reais(mov['creditos'])}, "
                    f"saiu {reais(mov['debitos'])}.")
        st.table([{"envolvido": e["nome"], "CPF": e["cpf_mascarado"], "contas": ", ".join(e["contas"]),
                   "papel": e["papel"]} for e in rif["envolvidos"]])


def _fatos_por_conta(g: dict, contas: list[str]) -> list[dict]:
    ss = st.session_state
    rif = (ss.rifs.get(g["grupo_id"]) or {}).get("rif") or {}
    titulares = {c: e for e in rif.get("envolvidos", []) for c in e["contas"]}
    recebido = {cp["conta_id"]: cp["recebido"] for cp in rif.get("contrapartes_principais", [])}
    fatos = []
    for conta in contas:
        citacoes = []
        for bid in g["itens"]:
            item = ss.lidos.get(bid)
            if not item:
                continue
            for d in item["dados"]:
                if d["campo"] == "conta" and d.get("aceito", True) and d.get("padronizado") == conta:
                    citacoes.append({"bo": bid, "trecho": d["trecho"]})
        do_rif = []
        if conta in titulares:
            e = titulares[conta]
            do_rif.append(f"titular {e['nome']} ({e['cpf_mascarado']}), com comunicação ao COAF")
        if conta in recebido:
            do_rif.append(f"recebeu {reais(recebido[conta])} das contas da rede")
        fatos.append({"conta": conta, "citacoes": citacoes, "do_rif": do_rif, "rif_id": rif.get("id")})
    return fatos


def _minuta(g: dict, inquerito: str, fatos: list[dict]) -> str:
    r = estado.resumo(g)
    linhas = [
        "EXCELENTÍSSIMO(A) SENHOR(A) JUIZ(A) DE DIREITO",
        "",
        f"Inquérito {inquerito}. A autoridade policial representa pelo afastamento do sigilo bancário "
        f"(LC 105/2001, art. 1º, § 4º), restrito às {len(fatos)} contas abaixo, ligadas a uma mesma rede "
        f"de golpes com {r['vitimas']} vítimas e prejuízo somado de {reais(r['prejuizo'])}.",
        "",
    ]
    for n, f in enumerate(fatos, 1):
        linhas.append(f"{n}. Conta {f['conta']}")
        for c in f["citacoes"]:
            linhas.append(f'   - citada no {c["bo"]}: "{c["trecho"]}"')
        for fato in f["do_rif"]:
            linhas.append(f"   - segundo o {f['rif_id']}: {fato}")
        if not f["citacoes"]:
            linhas.append("   - não aparece em nenhum BO: é pista nova, apontada pelo RIF" if f["do_rif"]
                          else "   - ligada à rede por chave Pix citada nos BOs (ver dossiê)")
        linhas.append("")
    linhas += [
        "O RIF foi usado como inteligência, não como prova, e foi pedido depois da análise dos BOs. Pede-se o "
        "extrato do período apenas destas contas, para seguir o caminho do dinheiro.",
        "",
        "Rascunho preparado pelo Rastro para revisão e assinatura do delegado.",
    ]
    return "\n".join(linhas)


def _pedido(g: dict):
    ss = st.session_state
    gid = g["grupo_id"]
    resp = ss.rifs.get(gid)
    if not resp or resp["status"] == "recusado":
        st.info("Peça o RIF ao COAF primeiro.")
        return
    _, possiveis = _contas_possiveis(g)
    if not possiveis:
        st.info("Sem conta na rede nem no RIF, não há pedido.")
        return
    esq, dir_ = st.columns([2, 1])
    contas = esq.multiselect("Contas do pedido", possiveis, default=possiveis,
                             key=f"contas_{gid}")
    inquerito = dir_.text_input("Inquérito", value=f"IP {gid}/2026", key=f"inq_{gid}")
    if not contas:
        return
    texto = _minuta(g, inquerito, _fatos_por_conta(g, contas))
    st.markdown(f'<div class="rs-minuta">{html.escape(texto).replace(chr(10), "&#10;")}</div>', unsafe_allow_html=True)
    enviado = next((x for x in ss.pedidos if x["rede"] == gid and x["status"] != "negado"), None)
    if enviado:
        st.success(f"{enviado['id']} já foi enviado ao juiz ({enviado['status']}).")
        return
    st.button("Enviar ao juiz", type="primary", key=f"enviar_{gid}", on_click=enviar_ao_juiz, args=(g,))


def _contas_possiveis(g: dict) -> tuple[list[str], list[str]]:
    """(contas dos alvos, todas as que podem ir ao juiz): as da rede e, se veio RIF, as dele.

    Do RIF entram as contas dos titulares comunicados (quando os BOs só citam a chave Pix, é o RIF
    que diz qual conta está por trás dela) e as pistas novas, que só contam no segundo grupo.
    """
    resp = st.session_state.rifs.get(g["grupo_id"]) or {}
    contas_rede = list(g.get("contas", []))
    if resp.get("status") != "rif":
        return contas_rede, contas_rede
    rif = resp["rif"]
    titulares = [c for e in rif["envolvidos"] if e.get("papel") == "titular" for c in e["contas"]]
    pistas = [x["conta"] for x in pistas_do_rif(g, rif)]
    dos_alvos = list(dict.fromkeys(contas_rede + titulares))
    return dos_alvos, list(dict.fromkeys(dos_alvos + pistas))


def enviar_ao_juiz(g: dict):
    """Cria o pedido ao juiz com as contas escolhidas na tela (sem escolha, todas as da rede e do RIF)."""
    ss = st.session_state
    gid = g["grupo_id"]
    if any(x["rede"] == gid and x["status"] != "negado" for x in ss.pedidos):
        return
    contas_rede, possiveis = _contas_possiveis(g)
    escolhidas = ss.get(f"contas_{gid}")
    contas = [c for c in (possiveis if escolhidas is None else escolhidas) if c in possiveis]
    inquerito = (ss.get(f"inq_{gid}") or "").strip() or f"IP {gid}/2026"
    if not contas:
        return
    texto = _minuta(g, inquerito, _fatos_por_conta(g, contas))
    pedido = motor.criar_pedido(inquerito, contas, f"rede {gid}: {len(contas)} contas da rede e do RIF")
    pid = f"PED-{len(ss.pedidos) + 1:03d}"
    ss.pedidos.append({"id": pid, "rede": gid, "pedido": pedido, "minuta": texto, "status": "pendente",
                       "permitidas": possiveis, "rede_contas": contas_rede})
    motor.registrar("policia", "pedido_criado", f"{pid}: {len(contas)} contas da rede {gid}")
    estado.avisar(f"{pid} enviado ao juiz.")


# ---------------- Pedidos e cofre ----------------

def pedidos():
    ss = st.session_state
    topo("Pedidos e cofre", "O extrato só sai com a assinatura do juiz.")
    if not ss.pedidos:
        st.info("Nenhum pedido ainda.")
        return
    for p in reversed(ss.pedidos):
        with st.container(border=True):
            cartao_pedido(p)


def abrir_cofre(p: dict):
    """Abre o cofre com o pedido assinado. Se recusar, guarda o motivo para o cartão mostrar."""
    try:
        p["extratos"] = motor.abrir(p["pedido_assinado"], p["permitidas"])
    except (motor.CofreRecusado, motor.Indisponivel) as e:
        motor.registrar("cofre", "recusa", f"{p['id']}: {e}")
        st.session_state._erro_cofre = str(e)
        return
    motor.registrar("cofre", "cofre_aberto", f"{p['id']}: {len(p['pedido']['contas'])} contas")
    estado.avisar("Cofre aberto.")


def cartao_pedido(p: dict):
    tipo = {"pendente": "alerta", "assinado": "ok", "negado": "perigo"}[p["status"]]
    chips(chip(p["id"]), chip(f"rede {p['rede']}"), chip(p["status"], tipo),
          chip(f"{len(p['pedido']['contas'])} contas"))
    if p["status"] == "pendente":
        st.markdown("**Cofre trancado.** Aguardando a assinatura do juiz.")
        return
    if p["status"] == "negado":
        st.markdown("O juiz negou este pedido.")
        return
    erro = st.session_state.pop("_erro_cofre", None)
    if erro:
        st.error(f"Cofre recusou: {erro}")
    cols = st.columns(2)
    cols[0].button("Abrir o cofre", key=f"abrir_{p['id']}", type="primary", width="stretch",
                   on_click=abrir_cofre, args=(p,))
    if cols[1].button("Tentar abrir com o pedido alterado", key=f"alterar_{p['id']}", width="stretch",
                      help="Acrescenta uma conta depois da assinatura, para mostrar que o cofre recusa."):
        alterado = dict(p["pedido_assinado"])
        alterado["contas"] = list(alterado["contas"]) + ["AUR-0001-0067890-3"]
        try:
            motor.abrir(alterado, p["permitidas"])
            st.warning("O cofre abriu um pedido alterado. Isso não deveria acontecer.")
        except (motor.CofreRecusado, motor.Indisponivel) as e:
            motor.registrar("cofre", "recusa", f"{p['id']} alterado: {e}")
            st.error(f"Cofre recusou: {e}")
    if p.get("extratos"):
        _caminho_do_dinheiro(p)


def _caminho_do_dinheiro(p: dict):
    extratos = p["extratos"]
    pedidas = [c for c in p["pedido"]["contas"] if c in p.get("rede_contas", p["pedido"]["contas"])]
    centrais = [e for e in extratos if e["conta_id"] not in pedidas]
    # A central pedida conta mesmo sem extrato próprio: o repasse aparece no extrato de quem enviou.
    ids_centrais = {c for c in p["pedido"]["contas"] if c not in pedidas} | {e["conta_id"] for e in centrais}
    chegou = sum(l["valor"] for e in extratos if e["conta_id"] in pedidas for l in e["lancamentos"]
                 if l["tipo"] == "saida" and l["contraparte"] in ids_centrais)
    saiu = sum(l["valor"] for e in centrais for l in e["lancamentos"] if l["tipo"] == "saida")
    st.markdown("##### O caminho do dinheiro")
    c1, c2, c3 = st.columns(3)
    c1.metric("Contas laranja", len(pedidas))
    c2.metric("Repassado à conta central", reais(chegou))
    c3.metric("Saiu da central", reais(saiu))
    st.graphviz_chart(grafo_dinheiro(extratos, pedidas), width="stretch")
    st.caption("Nenhum BO citava a conta central. O RIF apontou, o extrato confirmou.")
