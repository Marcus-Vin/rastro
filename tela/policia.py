"""Páginas do perfil Polícia: caixa de entrada, redes, dossiê e pedidos."""

import html

import streamlit as st

from tela import dados, estado, guia, motor, nav
from tela.visual import chip, chips, destacar, fontes_do_bo, grafo_dinheiro, grafo_rede, mostrar_leitura, reais, topo


def _preencher_exemplo():
    st.session_state["novo_texto"] = dados.ao_vivo_exemplo().get("texto", "")


def _abrir_rede(gid: str):
    st.session_state.rede_aberta = gid
    st.session_state.aba_dossie = "Mapa"
    nav.ir_depois("dossie")


# ---------------- Caixa de entrada ----------------

def caixa_entrada():
    ss = st.session_state
    topo("Caixa de entrada", "Delegacia de Repressão a Estelionato (fictícia). BOs de golpe que chegaram hoje.")
    registrado = ss.pop("aviso_registro", None)
    if registrado:
        st.success(registrado)

    pend = estado.pendentes()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("BOs no histórico", len(ss.lidos) - len(ss.lidos_hoje))
    c2.metric("Chegaram hoje", len(ss.lote))
    c3.metric("Aguardando leitura", len(pend))
    c4.metric("Redes abertas", len(ss.redes))

    tem_chave = motor.tem_chave()
    cols = st.columns([3, 2, 3], vertical_alignment="center")
    ao_vivo = cols[1].toggle("IA ao vivo", key="ao_vivo", disabled=not tem_chave,
                             help="Lê os BOs novos chamando a API agora." if tem_chave
                             else "Sem chave da API no .env: usa as leituras gravadas.")
    if pend and guia.atual() > 0:
        if cols[0].button(f"Rodar o Rastro nos {len(pend)} BOs novos", type="primary", width="stretch"):
            with st.status("O Rastro está lendo os BOs novos...", expanded=True) as status:
                estado.processar_lote(ao_vivo, st.write)
                status.update(label="Lote lido.", state="complete", expanded=False)
            st.rerun()

    st.markdown("#### Lote de hoje")
    for bid in ss.lote:
        bo = ss.bos[bid]
        texto_destino, tipo = estado.destino(bid)
        with st.container(border=True):
            cab, lado = st.columns([5, 2], vertical_alignment="top")
            marca = chip("BO da Ana", "alerta") if bid == estado.ANA else ""
            cab.markdown(f"**{html.escape(bid)}** &nbsp; {marca}<br><span style='color:#5c5a52;font-size:.88rem'>"
                         f"{html.escape(bo['delegacia'])}, {html.escape(bo['registrado_em'])}</span>",
                         unsafe_allow_html=True)
            resumo_bo = bo["texto"][:220] + ("..." if len(bo["texto"]) > 220 else "")
            cab.markdown(f'<div style="font-family:\'Source Serif 4\',Georgia,serif;font-size:1rem;line-height:1.55">'
                         f'{html.escape(resumo_bo)}</div>', unsafe_allow_html=True)
            lado.markdown(chip(texto_destino, tipo), unsafe_allow_html=True)
            g = estado.rede_de(bid)
            if g:
                lado.button("Abrir a rede", key=f"abrir_{bid}", on_click=_abrir_rede, args=(g["grupo_id"],),
                            width="stretch")
            if bid in ss.lidos:
                with st.expander("Ver o que a IA leu e o código conferiu"):
                    mostrar_leitura(fontes_do_bo(bo), ss.lidos[bid])

    st.markdown("#### Teste com um BO seu")
    with st.container(border=True):
        st.caption("Escreva um relato como uma vítima escreveria. Se ele citar uma chave ou conta da rede, "
                   "o Rastro liga o caso a ela.")
        st.text_area("Relato da vítima", key="novo_texto", height=120, label_visibility="collapsed",
                     placeholder="Ex.: comprei uma moto pela internet e mandei o Pix para a chave ...")
        cols = st.columns([2, 2, 3], vertical_alignment="bottom")
        delegacia = cols[2].text_input("Delegacia", value="Plantão", key="nova_delegacia")
        if dados.modo() == "exemplo":
            cols[1].button("Usar um relato de exemplo", on_click=_preencher_exemplo, width="stretch")
        if cols[0].button("Registrar o BO", type="primary", width="stretch"):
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
    topo("Redes", "Casos que pareciam separados, ligados pelas mesmas contas e chaves. Em ordem de tamanho.")
    if not ss.redes:
        st.info("Nenhuma rede ainda. Rode o Rastro no lote da caixa de entrada.")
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
            if g["grupo_id"] in ss.hub:
                partes.append(chip("banco consultado", "azul"))
            cols[0].markdown(" ".join(partes), unsafe_allow_html=True)
            cols[1].button("Abrir dossiê", key=f"dossie_{g['grupo_id']}", type="primary", width="stretch",
                           on_click=_abrir_rede, args=(g["grupo_id"],))
    soltos = [i for i in ss.lidos if i.startswith("BO-") and not estado.rede_de(i)]
    st.caption(f"{len(soltos)} BOs sem ligação com outro caso ficam como casos soltos.")


# ---------------- Dossiê ----------------

ABAS = ["Mapa", "Ligações e travas", "Vítimas (BOs)", guia.ABA_BANCO, guia.ABA_PEDIDO]


def dossie():
    ss = st.session_state
    if not ss.redes:
        topo("Dossiê da rede")
        st.info("Nenhuma rede ainda. Rode o Rastro no lote da caixa de entrada.")
        return
    ordem = [g["grupo_id"] for g in estado.redes_ordenadas()]
    padrao = estado.rede_de(estado.ANA)
    atual = ss.rede_aberta if ss.rede_aberta in ordem else (padrao["grupo_id"] if padrao else ordem[0])
    g = next(x for x in ss.redes if x["grupo_id"] == atual)
    r = estado.resumo(g)
    cab, escolha = st.columns([4, 1], vertical_alignment="bottom")
    with cab:
        topo(f"Dossiê da rede {atual}", "Cada afirmação aponta para o trecho de onde saiu. "
                                        "Linha cheia é dado igual; tracejada é hipótese.")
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
        st.graphviz_chart(grafo_rede(g, ss.lidos, ss.bos, ss.travas), width="content")
        st.caption("Caixa branca: BO (amarela: o da Ana). Caixa preta: conta. Cinza: chave Pix. "
                   "Tracejado escuro: provável, 1 dígito de diferença. Tracejado vermelho: o código barrou a ligação. "
                   "Pontilhado: mesmo roteiro, só uma sugestão ao investigador.")
    with abas[1]:
        _ligacoes(g)
    with abas[2]:
        bos_da_rede = [i for i in g["itens"] if i in ss.bos]
        escolhido = st.selectbox("BO", bos_da_rede,
                                 index=bos_da_rede.index(estado.ANA) if estado.ANA in bos_da_rede else 0)
        mostrar_leitura(fontes_do_bo(ss.bos[escolhido]), ss.lidos.get(escolhido))
    with abas[3]:
        _hub(g)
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


def _hub(g: dict):
    ss = st.session_state
    gid = g["grupo_id"]
    ids = _ids_da_rede(g)
    st.markdown(f"A polícia não vê os dados do banco e o banco não vê os BOs. Cada lado manda ao hub só os "
                f"identificadores **cifrados**; o hub compara e cada lado descobre apenas o que tem em comum. "
                f"Esta rede tem **{len(ids)} identificadores** entre chaves e contas.")
    if st.button("Consultar o banco pelo hub", type="primary", key=f"hub_{gid}"):
        resultado = motor.cruzar(ids, dados.banco_ids())
        ss.hub[gid] = resultado
        motor.registrar("policia", "lista_enviada", f"{len(ids)} identificadores cifrados da rede {gid}")
        motor.registrar("banco", "lista_enviada", f"{len(resultado['banco'])} identificadores cifrados")
        motor.registrar("hub", "cruzamento_feito", f"{len(resultado['batidas'])} em comum")
        ss.consultas_banco.append({"em": motor.agora(), "quantos": resultado["banco_ve"]["quantos_bateram"],
                                   "enviados": len(resultado["banco"])})
        st.rerun()
    resultado = ss.hub.get(gid)
    if not resultado:
        return
    contas = [p for p in resultado["policia_ve"] if p["identificador"].startswith("conta:")]
    total = sum(p["contestacoes"] for p in (contas or resultado["policia_ve"]))
    c1, c2, c3 = st.columns(3)
    c1.metric("Identificadores em comum", len(resultado["batidas"]))
    c2.metric("Contas que o banco também marcou", len(contas))
    c3.metric("Contestações que a polícia não tinha", f"+{total}")
    batidas = set(resultado["batidas"])
    cols = st.columns(2)
    for col, titulo, lista in ((cols[0], "O que a polícia mandou", resultado["policia"]),
                               (cols[1], "O que o banco mandou", resultado["banco"])):
        col.markdown(f"**{titulo}** <span style='color:#5c5a52'>(cifrado; grifado = bateu)</span>",
                     unsafe_allow_html=True)
        col.markdown("".join(f'<div class="rs-hex{" bate" if c in batidas else ""}">{html.escape(c[:40])}…</div>'
                             for c in lista), unsafe_allow_html=True)
    st.markdown("**O que a polícia fica sabendo**")
    st.dataframe([{"identificador": p["identificador"], "contestações no banco": p["contestacoes"]}
                  for p in resultado["policia_ve"]], hide_index=True, width="stretch")
    st.markdown(f"**O que o banco fica sabendo:** que {resultado['banco_ve']['quantos_bateram']} bateram. "
                "Não sabe quais, nem de qual investigação.")
    st.caption(f"Cruzamento: {motor.origem('rastro.hub.psi', 'cruzar')}, protocolo Diffie-Hellman sobre X25519.")


def _fatos_por_conta(g: dict, contas: list[str]) -> list[dict]:
    ss = st.session_state
    resultado = ss.hub[g["grupo_id"]]
    contest = {p["identificador"]: p["contestacoes"] for p in resultado["policia_ve"]}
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
        fatos.append({"conta": conta, "contestacoes": contest.get(f"conta:{conta}", 0), "citacoes": citacoes})
    return fatos


def _minuta(g: dict, inquerito: str, fatos: list[dict]) -> str:
    r = estado.resumo(g)
    linhas = [
        "EXCELENTÍSSIMO(A) SENHOR(A) JUIZ(A) DE DIREITO",
        "",
        f"Inquérito {inquerito}. A autoridade policial representa pelo afastamento do sigilo bancário "
        f"(LC 105/2001, art. 1º, § 4º), restrito às {len(fatos)} contas abaixo, que recebem valores de uma mesma rede "
        f"de golpes com {r['vitimas']} vítimas e prejuízo somado de {reais(r['prejuizo'])}.",
        "",
    ]
    for n, f in enumerate(fatos, 1):
        linhas.append(f"{n}. Conta {f['conta']}")
        for c in f["citacoes"]:
            linhas.append(f'   - citada no {c["bo"]}: "{c["trecho"]}"')
        if not f["citacoes"]:
            linhas.append("   - ligada à rede por chave Pix citada nos BOs (ver dossiê)")
        linhas.append(f"   - a instituição registra {f['contestacoes']} contestações de golpe para esta conta "
                      "(informação obtida por cruzamento cego, sem acesso aos dados do banco)")
        linhas.append("")
    linhas += [
        "Pede-se o extrato do período apenas destas contas, para seguir o caminho do dinheiro. Contas sem vínculo "
        "direto com os BOs não foram incluídas.",
        "",
        "Rascunho preparado pelo Rastro para revisão e assinatura do delegado.",
    ]
    return "\n".join(linhas)


def _pedido(g: dict):
    ss = st.session_state
    gid = g["grupo_id"]
    resultado = ss.hub.get(gid)
    if not resultado:
        st.info("Primeiro consulte o banco pelo hub: só entra no pedido conta que bateu nos dois lados.")
        return
    contas_batidas = [p["identificador"].split(":", 1)[1] for p in resultado["policia_ve"]
                      if p["identificador"].startswith("conta:")]
    if not contas_batidas:
        st.info("Nenhuma conta desta rede bateu no hub. Sem conta em comum, não há pedido fundamentado.")
        return
    esq, dir_ = st.columns([2, 1])
    contas = esq.multiselect("Contas do pedido (só as que bateram no hub)", contas_batidas, default=contas_batidas,
                             key=f"contas_{gid}")
    inquerito = dir_.text_input("Inquérito", value=f"IP-2026/{gid}", key=f"inq_{gid}")
    if not contas:
        return
    texto = _minuta(g, inquerito, _fatos_por_conta(g, contas))
    st.caption("Fundamentação conta por conta, montada a partir dos BOs e do hub. "
               "Todo BO citado existe e todo trecho está no texto original.")
    st.markdown(f'<div class="rs-minuta">{html.escape(texto)}</div>', unsafe_allow_html=True)
    enviado = next((p for p in ss.pedidos if p["rede"] == gid and p["status"] != "negado"), None)
    if enviado:
        st.success(f"{enviado['id']} já foi enviado ao juiz ({enviado['status']}).")
        return
    if st.button("Enviar ao juiz", type="primary", key=f"enviar_{gid}"):
        pedido = motor.criar_pedido(inquerito, contas, f"rede {gid}: {len(contas)} contas que bateram no hub")
        pid = f"PED-{len(ss.pedidos) + 1:03d}"
        ss.pedidos.append({"id": pid, "rede": gid, "pedido": pedido, "minuta": texto, "status": "pendente",
                           "batidas": contas_batidas})
        motor.registrar("policia", "pedido_criado", f"{pid}: {len(contas)} contas da rede {gid}")
        st.rerun()


# ---------------- Pedidos e cofre ----------------

def pedidos():
    ss = st.session_state
    topo("Pedidos e cofre", "O extrato fica trancado e só sai com a assinatura do juiz, e só das contas autorizadas.")
    if not ss.pedidos:
        st.info("Nenhum pedido ainda. Abra o dossiê de uma rede, consulte o banco pelo hub e prepare o pedido.")
        return
    for p in reversed(ss.pedidos):
        with st.container(border=True):
            tipo = {"pendente": "alerta", "assinado": "ok", "negado": "perigo"}[p["status"]]
            chips(chip(p["id"]), chip(f"rede {p['rede']}"), chip(p["status"], tipo),
                  chip(f"{len(p['pedido']['contas'])} contas"))
            if p["status"] == "pendente":
                st.markdown("**Cofre trancado.** Aguardando a assinatura do juiz.")
                continue
            if p["status"] == "negado":
                st.markdown("O juiz negou este pedido.")
                continue
            st.caption(f"Assinatura do juiz: {p['pedido_assinado'].get('assinatura', '')[:40]}… "
                       f"(cofre: {motor.origem('rastro.hub.cofre', 'abrir')})")
            cols = st.columns(2)
            if cols[0].button("Abrir o cofre", key=f"abrir_{p['id']}", type="primary", width="stretch"):
                try:
                    p["extratos"] = motor.abrir(p["pedido_assinado"], p["batidas"])
                    motor.registrar("cofre", "cofre_aberto", f"{p['id']}: {len(p['pedido']['contas'])} contas")
                    st.rerun()
                except (motor.CofreRecusado, motor.Indisponivel) as e:
                    motor.registrar("cofre", "recusa", f"{p['id']}: {e}")
                    st.error(f"Cofre recusou: {e}")
            if cols[1].button("Tentar abrir com o pedido alterado", key=f"alterar_{p['id']}", width="stretch",
                              help="Acrescenta uma conta depois da assinatura, para mostrar que o cofre recusa."):
                alterado = dict(p["pedido_assinado"])
                alterado["contas"] = list(alterado["contas"]) + ["AUR-0001-0067890-3"]
                try:
                    motor.abrir(alterado, p["batidas"] + ["AUR-0001-0067890-3"])
                    st.warning("O cofre abriu um pedido alterado. Isso não deveria acontecer.")
                except (motor.CofreRecusado, motor.Indisponivel) as e:
                    motor.registrar("cofre", "recusa", f"{p['id']} alterado: {e}")
                    st.error(f"Cofre recusou: {e}")
            if p.get("extratos"):
                _caminho_do_dinheiro(p)


def _caminho_do_dinheiro(p: dict):
    extratos = p["extratos"]
    pedidas = p["pedido"]["contas"]
    centrais = [e for e in extratos if e["conta_id"] not in pedidas]
    chegou = sum(l["valor"] for e in extratos if e["conta_id"] in pedidas for l in e["lancamentos"]
                 if l["tipo"] == "saida" and l["contraparte"] in {c["conta_id"] for c in centrais})
    saiu = sum(l["valor"] for e in centrais for l in e["lancamentos"] if l["tipo"] == "saida")
    st.markdown("##### O caminho do dinheiro")
    c1, c2, c3 = st.columns(3)
    c1.metric("Contas laranja", len(pedidas))
    c2.metric("Repassado à conta central", reais(chegou))
    c3.metric("Saiu da central (saque, cripto)", reais(saiu))
    st.graphviz_chart(grafo_dinheiro(extratos, pedidas), width="stretch")
    st.caption("A conta central não aparece em nenhum BO: só o extrato mostra. Titular não é controlador; "
               "é o ponto de partida da investigação.")
