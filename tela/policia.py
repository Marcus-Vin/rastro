"""Páginas do perfil Polícia: caixa de entrada, redes, dossiê e pedidos."""

import html

import streamlit as st

from tela import dados, estado, motor, nav
from tela.visual import (aviso, chip, chips, destacar, fontes_do_bo, grafo_dinheiro, grafo_rede, legenda,
                         mostrar_leitura, reais, topo)


def _modo_exemplo():
    if dados.modo() == "exemplo":
        aviso("Modo exemplo: dados de saidas/exemplo/, até P1, P2 e P3 gerarem as saídas reais. Tudo é sintético.")


def _preencher_exemplo():
    st.session_state["novo_texto"] = dados.ao_vivo_exemplo().get("texto", "")


# ---------------- Caixa de entrada ----------------

def caixa_entrada():
    ss = st.session_state
    topo("Caixa de entrada", "Delegacia de Repressão a Estelionato (fictícia) · BOs de golpe que chegaram hoje")
    _modo_exemplo()
    aviso_lote = ss.pop("aviso_lote", None)
    if aviso_lote:
        st.success("🔗 " + aviso_lote)
    registrado = ss.pop("aviso_registro", None)
    if registrado:
        st.success(registrado)

    pend = estado.pendentes()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("BOs no histórico", len(ss.lidos) - len(ss.lidos_hoje))
    c2.metric("Chegaram hoje", len(ss.lote))
    c3.metric("Aguardando leitura", len(pend))
    c4.metric("Redes abertas", len(ss.redes))

    with st.expander("➕ Registrar um BO agora (o jurado pode escrever um)"):
        st.text_area("Relato da vítima", key="novo_texto", height=110,
                     placeholder="Ex.: comprei uma moto pela internet, mandei o pix pra chave ...")
        cols = st.columns([2, 1, 1])
        delegacia = cols[0].text_input("Delegacia", value="Plantão", key="nova_delegacia")
        if dados.modo() == "exemplo":
            cols[1].button("Usar o BO de exemplo", on_click=_preencher_exemplo)
        if cols[2].button("Registrar BO", type="secondary"):
            texto = ss.get("novo_texto", "").strip()
            if len(texto) < 20:
                st.warning("Escreva o relato com pelo menos uma frase.")
            else:
                bid = estado.novo_bo(texto, delegacia)
                motor.registrar("policia", "bo_registrado", f"{bid} entrou no lote de hoje")
                ss.aviso_registro = f"{bid} entrou no lote. Agora é só rodar o Rastro."
                st.rerun()

    tem_chave = motor.tem_chave()
    cols = st.columns([2, 2, 3])
    ao_vivo = cols[1].toggle("IA ao vivo", value=False, disabled=not tem_chave,
                             help="Chama a API para ler os BOs novos. Sem chave, usa as leituras gravadas (replay)."
                             if tem_chave else "Sem ANTHROPIC_API_KEY no .env: usa as leituras gravadas (replay).")
    if cols[0].button(f"▶ Rodar o Rastro no lote ({len(pend)} BOs)", type="primary", disabled=not pend,
                      width="stretch"):
        ja_tinha_ana = estado.ANA in ss.lidos_hoje
        with st.status("O Rastro está lendo os BOs novos...", expanded=True) as status:
            estado.processar_lote(ao_vivo, st.write)
            status.update(label="Lote lido. Veja para onde cada BO foi.", state="complete", expanded=False)
        ana = estado.rede_de(estado.ANA)
        if estado.ANA in ss.lidos_hoje and ana and not ja_tinha_ana:
            r = estado.resumo(ana)
            ss.aviso_lote = (f"O BO de {reais(estado.valor_do_bo(estado.ANA))} da Ana, que seria arquivado, entrou numa "
                             f"rede de {r['vitimas']} vítimas e {reais(r['prejuizo'])}.")
        st.rerun()

    st.markdown("#### Lote de hoje")
    for bid in ss.lote:
        bo = ss.bos[bid]
        texto_destino, tipo = estado.destino(bid)
        with st.container(border=True):
            topo_cols = st.columns([5, 2])
            topo_cols[0].markdown(f"**{bid}** · {bo['delegacia']} · {bo['registrado_em']}"
                                  + (" · ⭐ BO da Ana" if bid == estado.ANA else ""))
            topo_cols[0].caption(bo["texto"][:190] + ("..." if len(bo["texto"]) > 190 else ""))
            topo_cols[1].markdown(chip(texto_destino, tipo), unsafe_allow_html=True)
            g = estado.rede_de(bid)
            if g and topo_cols[1].button("Abrir a rede", key=f"abrir_{bid}"):
                ss.rede_aberta = g["grupo_id"]
                nav.ir("dossie")
            if bid in ss.lidos:
                with st.expander("Ver o que a IA leu"):
                    mostrar_leitura(fontes_do_bo(bo), ss.lidos[bid])


# ---------------- Redes ----------------

def redes():
    ss = st.session_state
    topo("Redes", "Casos que parecem separados, ligados pelo dinheiro. Em ordem de prioridade.")
    _modo_exemplo()
    if not ss.redes:
        st.info("Nenhuma rede ainda. Rode o Rastro no lote da caixa de entrada.")
        return
    for g in estado.redes_ordenadas():
        r = estado.resumo(g)
        with st.container(border=True):
            cols = st.columns([4, 1])
            cols[0].markdown(f"### Rede {g['grupo_id']}")
            partes = [chip(f"{r['vitimas']} vítimas", "azul"), chip(reais(r["prejuizo"]), "alerta"),
                      chip(f"{r['contas']} contas", "neutro")]
            if r["hoje"]:
                partes.append(chip(f"+{len(r['hoje'])} BOs de hoje: {', '.join(r['hoje'])}", "ok"))
            if estado.ANA in g["itens"]:
                partes.append(chip("inclui o BO da Ana", "ok"))
            if g["grupo_id"] in ss.hub:
                partes.append(chip("banco consultado", "azul"))
            cols[0].markdown(" ".join(partes), unsafe_allow_html=True)
            if cols[1].button("Abrir dossiê", key=f"dossie_{g['grupo_id']}", type="primary", width="stretch"):
                ss.rede_aberta = g["grupo_id"]
                nav.ir("dossie")
    soltos = [i for i in ss.lidos if i.startswith("BO-") and not estado.rede_de(i)]
    st.caption(f"{len(soltos)} BOs sem ligação com outro caso (casos soltos).")


# ---------------- Dossiê ----------------

def dossie():
    ss = st.session_state
    if not ss.redes:
        topo("Dossiê da rede")
        st.info("Nenhuma rede ainda. Rode o Rastro no lote da caixa de entrada.")
        return
    ordem = [g["grupo_id"] for g in estado.redes_ordenadas()]
    atual = ss.rede_aberta if ss.rede_aberta in ordem else ordem[0]
    gid = st.selectbox("Rede", ordem, index=ordem.index(atual), label_visibility="collapsed")
    ss.rede_aberta = gid
    g = next(x for x in ss.redes if x["grupo_id"] == gid)
    r = estado.resumo(g)
    topo(f"Dossiê da rede {gid}", "Cada afirmação aponta para o trecho de onde saiu. Linha cheia é fato; tracejada é hipótese.")
    _modo_exemplo()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Vítimas", r["vitimas"])
    c2.metric("Prejuízo somado", reais(r["prejuizo"]))
    c3.metric("Contas citadas", r["contas"])
    c4.metric("Ligações", len(g.get("ligacoes", [])))

    abas = st.tabs(["Mapa", "Ligações e travas", "Vítimas (BOs)", "Banco, pelo hub cego", "Pedido ao juiz"])
    with abas[0]:
        st.graphviz_chart(grafo_rede(g, ss.lidos, ss.bos, ss.travas), width="stretch")
        st.caption("Azul: BO. Amarelo: chave Pix. Laranja: conta. Tracejado laranja: ligação provável (1 dígito). "
                   "Tracejado vermelho: o código barrou. Tracejado cinza: mesmo roteiro, só sugestão.")
    with abas[1]:
        _ligacoes(g)
    with abas[2]:
        bos_da_rede = [i for i in g["itens"] if i in ss.bos]
        escolhido = st.selectbox("BO", bos_da_rede, index=bos_da_rede.index(estado.ANA) if estado.ANA in bos_da_rede else 0)
        legenda()
        mostrar_leitura(fontes_do_bo(ss.bos[escolhido]), ss.lidos.get(escolhido))
    with abas[3]:
        _hub(g)
    with abas[4]:
        _pedido(g)


def _ligacoes(g: dict):
    ss = st.session_state
    st.markdown("##### Por que estes casos estão juntos")
    for lig in g.get("ligacoes", []):
        tipo = {"certa": ("mesmo dado", "ok"), "provavel": ("provável", "alerta")}.get(lig["tipo"], (lig["tipo"], "neutro"))
        with st.container(border=True):
            chips(chip(tipo[0], tipo[1]), chip(f"{lig['a']} ↔ {lig['b']}", "neutro"))
            st.markdown(lig["motivo"])
            cols = st.columns(2)
            for col, bid, trecho in zip(cols, (lig["a"], lig["b"]), lig.get("trechos", ["", ""])):
                col.caption(bid)
                col.markdown(destacar(trecho, []), unsafe_allow_html=True)
    travas = [t for t in ss.travas if t["a"] in g["itens"] or t["b"] in g["itens"]]
    if travas:
        st.markdown("##### O que o Rastro viu e não juntou")
        for t in travas:
            tipo = ("sugestão ao investigador", "neutro") if t["tipo"] == "jeito" else (f"barrado: {t['tipo']}", "perigo")
            with st.container(border=True):
                chips(chip(tipo[0], tipo[1]), chip(f"{t['a']} × {t['b']}", "neutro"))
                st.markdown(t["motivo"])
                cols = st.columns(2)
                for col, bid, trecho in zip(cols, (t["a"], t["b"]), t.get("trechos", ["", ""])):
                    col.caption(bid)
                    col.markdown(destacar(trecho, []), unsafe_allow_html=True)


def _ids_da_rede(g: dict) -> list[str]:
    ss = st.session_state
    return sorted({x for i in g["itens"] if i in ss.lidos for x in motor.identificadores(ss.lidos[i])})


def _hub(g: dict):
    ss = st.session_state
    gid = g["grupo_id"]
    ids = _ids_da_rede(g)
    st.markdown(f"A polícia não vê os dados do banco e o banco não vê os BOs. Os dois lados mandam ao hub só "
                f"identificadores **cifrados**; o hub compara e cada lado descobre apenas o que tem em comum. "
                f"Esta rede tem **{len(ids)} identificadores** (chaves e contas).")
    if st.button("🔒 Consultar o banco pelo hub", type="primary", key=f"hub_{gid}"):
        resultado = motor.cruzar(ids, dados.banco_ids())
        ss.hub[gid] = resultado
        motor.registrar("policia", "lista_enviada", f"{len(ids)} identificadores cifrados da rede {gid}")
        motor.registrar("banco", "lista_enviada", f"{len(resultado['banco'])} identificadores cifrados")
        motor.registrar("hub", "cruzamento_feito", f"{len(resultado['batidas'])} em comum")
        ss.consultas_banco.append({"em": motor.agora(), "quantos": resultado["banco_ve"]["quantos_bateram"],
                                   "enviados": len(resultado["banco"])})
    resultado = ss.hub.get(gid)
    if not resultado:
        return
    st.caption(f"Cruzamento: {motor.origem('rastro.hub.psi', 'cruzar')}. Protocolo Diffie-Hellman sobre X25519.")
    batidas = set(resultado["batidas"])
    cols = st.columns(2)
    for col, titulo, lista in ((cols[0], "Polícia (cifrado)", resultado["policia"]), (cols[1], "Banco (cifrado)", resultado["banco"])):
        col.markdown(f"**{titulo}**")
        col.markdown("".join(f'<div class="rs-hex{" bate" if c in batidas else ""}">{c[:28]}…</div>' for c in lista),
                     unsafe_allow_html=True)
    contas = [p for p in resultado["policia_ve"] if p["identificador"].startswith("conta:")]
    base = contas or resultado["policia_ve"]
    total = sum(p["contestacoes"] for p in base)
    c1, c2 = st.columns(2)
    c1.metric("Contas da rede que o banco também marcou", len(contas))
    c2.metric("Contestações no banco que a polícia não tinha", f"+{total}")
    st.markdown("**O que a polícia descobre:**")
    st.dataframe([{"identificador": p["identificador"], "contestações no banco": p["contestacoes"]}
                  for p in resultado["policia_ve"]], hide_index=True, width="stretch")
    st.markdown(chip(f"O banco descobre só que {resultado['banco_ve']['quantos_bateram']} bateram, não quais", "azul"),
                unsafe_allow_html=True)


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
        st.info("Primeiro consulte o banco pelo hub: só pode entrar no pedido conta que bateu nos dois lados.")
        return
    contas_batidas = [p["identificador"].split(":", 1)[1] for p in resultado["policia_ve"]
                      if p["identificador"].startswith("conta:")]
    if not contas_batidas:
        st.info("Nenhuma conta desta rede bateu no hub. Sem conta em comum, não há pedido fundamentado.")
        return
    contas = st.multiselect("Contas do pedido (só as que bateram no hub)", contas_batidas, default=contas_batidas,
                            key=f"contas_{gid}")
    inquerito = st.text_input("Inquérito", value=f"IP-2026/{gid}", key=f"inq_{gid}")
    if not contas:
        return
    fatos = _fatos_por_conta(g, contas)
    texto = _minuta(g, inquerito, fatos)
    st.caption("Fundamentação conta por conta, montada pelo código a partir dos BOs e do hub. "
               "Todo BO citado existe e todo trecho está no texto original.")
    st.markdown(f'<div class="rs-minuta">{html.escape(texto)}</div>', unsafe_allow_html=True)
    if st.button("Enviar ao juiz", type="primary", key=f"enviar_{gid}"):
        pedido = motor.criar_pedido(inquerito, contas, f"rede {gid}: {len(contas)} contas que bateram no hub")
        pid = f"PED-{len(ss.pedidos) + 1:03d}"
        ss.pedidos.append({"id": pid, "rede": gid, "pedido": pedido, "minuta": texto, "status": "pendente",
                           "batidas": contas_batidas})
        motor.registrar("policia", "pedido_criado", f"{pid}: {len(contas)} contas da rede {gid}")
        st.success(f"{pid} enviado. Troque o perfil para Juiz no menu lateral para assinar.")


# ---------------- Pedidos e cofre ----------------

def pedidos():
    ss = st.session_state
    topo("Pedidos ao juiz", "O extrato fica na zona vermelha e só sai com a assinatura do juiz.")
    _modo_exemplo()
    if not ss.pedidos:
        st.info("Nenhum pedido ainda. Abra o dossiê de uma rede, consulte o banco pelo hub e prepare o pedido.")
        return
    for p in reversed(ss.pedidos):
        with st.container(border=True):
            tipo = {"pendente": "alerta", "assinado": "ok", "negado": "perigo"}[p["status"]]
            chips(chip(p["id"], "neutro"), chip(f"rede {p['rede']}", "azul"), chip(p["status"], tipo),
                  chip(f"{len(p['pedido']['contas'])} contas", "neutro"))
            if p["status"] == "pendente":
                st.markdown("🔴 **Cofre trancado.** Aguardando a assinatura do juiz.")
                continue
            if p["status"] == "negado":
                continue
            st.caption(f"Assinatura do juiz: {p['pedido_assinado'].get('assinatura', '')[:40]}… "
                       f"(cofre: {motor.origem('rastro.hub.cofre', 'abrir')})")
            cols = st.columns(2)
            if cols[0].button("🔓 Abrir o cofre", key=f"abrir_{p['id']}", type="primary", width="stretch"):
                try:
                    p["extratos"] = motor.abrir(p["pedido_assinado"], p["batidas"])
                    motor.registrar("cofre", "cofre_aberto", f"{p['id']}: {len(p['pedido']['contas'])} contas")
                except (motor.CofreRecusado, motor.Indisponivel) as e:
                    motor.registrar("cofre", "recusa", f"{p['id']}: {e}")
                    st.error(f"Cofre recusou: {e}")
            if cols[1].button("Tentar abrir com o pedido alterado", key=f"alterar_{p['id']}", width="stretch"):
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
    st.markdown("##### O caminho do dinheiro")
    st.graphviz_chart(grafo_dinheiro(extratos, pedidas), width="stretch")
    centrais = [e for e in extratos if e["conta_id"] not in pedidas]
    chegou = sum(l["valor"] for e in extratos if e["conta_id"] in pedidas for l in e["lancamentos"]
                 if l["tipo"] == "saida" and l["contraparte"] in {c["conta_id"] for c in centrais})
    saiu = sum(l["valor"] for e in centrais for l in e["lancamentos"] if l["tipo"] == "saida")
    c1, c2, c3 = st.columns(3)
    c1.metric("Contas laranja", len(pedidas))
    c2.metric("Repassado à conta central", reais(chegou))
    c3.metric("Saiu da central (saque, cripto)", reais(saiu))
    st.caption("A conta central não aparece em nenhum BO: só o extrato mostra. Titular não é controlador; "
               "é o ponto de partida da investigação.")
