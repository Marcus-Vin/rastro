/* Página de análise do Rastro. Todo texto que chega da API é dado não confiável (a IA pode repetir
   um BO de ataque): só entra na página por textContent e createElement, nunca como HTML. */
(function () {
  'use strict';

  var ROTULO = { chave: 'Chave Pix', cpf: 'CPF', conta: 'Conta', bo: 'BO novo' };
  var DICA = { chave: 'telefone, e-mail ou chave aleatória', cpf: 'ex.: 123.456', conta: 'ex.: AUR-0001-0045123-9' };
  var NOME_DO_ACHADO = {
    mesma_rede: ['mesma rede', 'ok'], citado_em: ['citado em BOs', ''], trava: ['o grafo não juntou', 'perigo'],
    generico: ['dado genérico', ''], parecido: ['relato parecido', 'alerta'], sem_contexto: ['sem contexto', '']
  };
  var NOME_DO_ANEXO = { comprovante_pix: 'Comprovante Pix', conversa: 'Conversa' };
  var ERROS = {
    nao_gravada: 'Esta consulta não está gravada. Sem chave de API, a demonstração responde só às consultas gravadas.',
    agente_indisponivel: 'O agente de análise ainda não está instalado.',
    ocupado: 'Já há uma análise rodando. Tente de novo em instantes.'
  };
  var LIMITE_MS = 120000;
  var RE_BO = /^BO-\d{4}$/, RE_REDE = /^G-\d+$/, RE_IDENT = /^(chave|conta):(.+)$/;

  var $ = function (id) { return document.getElementById(id); };
  var form = $('form'), campoValor = $('campo-valor'), campoBo = $('campo-bo'), valor = $('valor'), texto = $('texto');
  var enviar = $('enviar'), status = $('status'), erro = $('erro'), relatorio = $('relatorio');
  var painel = $('painel'), painelTitulo = $('painel-titulo'), painelCorpo = $('painel-corpo');
  var consultas = [], ocupado = false, quemAbriu = null;

  function el(tag, classe, conteudo) {
    var no = document.createElement(tag);
    if (classe) no.className = classe;
    if (conteudo !== undefined && conteudo !== null) no.textContent = String(conteudo);
    return no;
  }
  function limpar(no) { while (no.firstChild) no.removeChild(no.firstChild); }
  function botao(classe, rotulo, aoClicar) {
    var b = el('button', classe, rotulo);
    b.type = 'button';
    b.addEventListener('click', function () { aoClicar(b); });
    return b;
  }
  function plural(n, um, varios) { return n + ' ' + (n === 1 ? um : varios); }
  function semMarca(t) { return String(t === undefined || t === null ? '' : t).replace(/<\/?\s*fonte>/g, ''); }

  /* ---------- formulário ---------- */

  function tipoEscolhido() { return form.elements.tipo.value; }

  function trocarTipo() {
    var tipo = tipoEscolhido(), eBo = tipo === 'bo';
    campoValor.hidden = eBo;
    campoBo.hidden = !eBo;
    if (!eBo) { $('rotulo-valor').textContent = ROTULO[tipo]; valor.placeholder = DICA[tipo]; }
  }

  function contar() {
    $('contador').textContent = texto.value.length + ' de 8000 caracteres (mínimo 20)';
  }

  function pedidoDoFormulario() {
    var tipo = tipoEscolhido();
    if (tipo === 'bo') {
      if (texto.value.length < 20) { mostrarErro('Escreva o relato do BO (ao menos 20 caracteres).'); texto.focus(); return null; }
      return { tipo: 'bo', texto: texto.value, anexos: [] };
    }
    var v = valor.value.trim();
    if (!v) { mostrarErro('Informe o valor a analisar.'); valor.focus(); return null; }
    return { tipo: tipo, valor: v };
  }

  function botoesGravadas(destino) {
    consultas.forEach(function (c) {
      if (!c || typeof c.rotulo !== 'string' || !c.pedido) return;
      destino.appendChild(botao('', c.rotulo, function () { analisar(c.pedido); }));
    });
  }

  /* ---------- a chamada ---------- */

  function mostrarErro(mensagem, comGravadas) {
    limpar(erro);
    erro.appendChild(el('p', '', mensagem));
    if (comGravadas && consultas.length) {
      var linha = el('div', 'botoes');
      botoesGravadas(linha);
      erro.appendChild(linha);
    }
    erro.hidden = false;
  }

  function travar(sim) {
    ocupado = sim;
    enviar.disabled = sim;
    Array.prototype.forEach.call(document.querySelectorAll('.botoes button, button.ev'), function (b) { b.disabled = sim; });
  }

  function analisar(pedido) {
    if (ocupado) return;
    erro.hidden = true;
    relatorio.hidden = true;
    fecharPainel(false);
    travar(true);
    var inicio = Date.now();
    status.textContent = 'Analisando… 0 s';
    var relogio = setInterval(function () {
      status.textContent = 'Analisando… ' + Math.round((Date.now() - inicio) / 1000) + ' s';
    }, 1000);
    var controle = new AbortController();
    var limite = setTimeout(function () { controle.abort(); }, LIMITE_MS);

    fetch('/api/analisar', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(pedido), signal: controle.signal
    }).then(function (resposta) {
      return resposta.json();
    }).then(function (corpo) {
      if (corpo && corpo.ok && corpo.resultado) { mostrarRelatorio(corpo.resultado, pedido); return; }
      var codigo = corpo && corpo.erro;
      mostrarErro(ERROS[codigo] || (corpo && corpo.mensagem) || 'Não deu para analisar.', codigo === 'nao_gravada');
    }).catch(function (falha) {
      mostrarErro(falha && falha.name === 'AbortError' ? 'A análise passou de 2 minutos.'
        : 'Não deu para falar com o servidor. Confira se ele está rodando.');
    }).then(function () {
      clearInterval(relogio);
      clearTimeout(limite);
      status.textContent = '';
      travar(false);
    });
  }

  /* ---------- o relatório ---------- */

  function evidencia(valorDaEvidencia) {
    var t = String(valorDaEvidencia);
    if (RE_BO.test(t)) return botao('ev', t, function (b) { abrirBo(t, b); });
    if (RE_REDE.test(t)) return botao('ev', t, function (b) { abrirRede(t, b); });
    var ident = RE_IDENT.exec(t);
    if (ident) {
      var b = botao('ev', t, function () { analisar({ tipo: ident[1], valor: ident[2].slice(0, 120) }); });
      b.title = 'Analisar este identificador';
      return b;
    }
    return el('span', 'ev', t);
  }

  function linhaDeEvidencias(lista) {
    var linha = el('div', 'evidencias');
    linha.appendChild(el('span', '', 'Evidências:'));
    lista.forEach(function (e) { linha.appendChild(evidencia(e)); });
    return linha;
  }

  function cartaoDoAchado(a) {
    var recusado = !a.aceito;
    var nome = NOME_DO_ACHADO[a.tipo] || [a.tipo || 'achado', ''];
    var cartao = el('article', 'achado' + (recusado ? ' recusado' : ''));
    cartao.appendChild(el('span', 'tipo ' + nome[1], nome[0]));
    cartao.appendChild(el('span', 'tipo ' + (recusado ? 'perigo' : 'ok'), recusado ? 'recusado pelo código' : 'conferido'));
    cartao.appendChild(el('p', 'afirmacao', a.afirmacao));
    if (a.motivo) cartao.appendChild(el('p', 'motivo', (recusado ? 'Recusado: ' : 'Observação: ') + a.motivo));
    if (a.evidencias && a.evidencias.length) cartao.appendChild(linhaDeEvidencias(a.evidencias));
    return cartao;
  }

  function mostrarRelatorio(r, pedido) {
    var entrada = r.entrada || {}, achados = r.achados || [], sugestoes = r.sugestoes || [];
    var aceitos = achados.filter(function (a) { return a.aceito; });
    var recusados = achados.filter(function (a) { return !a.aceito; });
    limpar(relatorio);

    var cab = el('div', 'cabecalho');
    var titulo = el('h2', '', 'Relatório da análise');
    titulo.id = 't-relatorio';
    titulo.tabIndex = -1;
    cab.appendChild(titulo);
    var linha = el('div', 'linha');
    linha.appendChild(el('span', 'chip', ROTULO[entrada.tipo] || entrada.tipo || 'entrada'));
    linha.appendChild(el('span', 'chip azul', entrada.identificador || entrada.valor || ''));
    if (entrada.tipo === 'bo' && entrada.identificador) linha.appendChild(el('span', 'chip', entrada.valor));
    linha.appendChild(el('span', 'chip', plural(Number(r.turnos) || 0, 'turno do agente', 'turnos do agente')));
    linha.appendChild(el('span', 'chip', plural(aceitos.length, 'achado conferido', 'achados conferidos')));
    linha.appendChild(el('span', 'chip', plural(recusados.length, 'recusado pelo código', 'recusados pelo código')));
    cab.appendChild(linha);
    if (pedido.tipo === 'bo' && pedido.texto) {
      cab.appendChild(el('p', 'trecho', pedido.texto.slice(0, 80) + (pedido.texto.length > 80 ? '…' : '')));
    }
    relatorio.appendChild(cab);
    if (r.aviso) {
      var aviso = el('div', 'aviso');
      aviso.appendChild(el('p', '', 'Aviso: ' + r.aviso));
      relatorio.appendChild(aviso);
    }

    var grafo = el('section', 'bloco');
    grafo.appendChild(el('h2', '', 'O que o grafo mostra'));
    if (!aceitos.length) {
      grafo.appendChild(el('p', 'vazio', achados.length ? 'Nenhum achado passou na conferência do código.'
        : 'A IA não concluiu nada sobre este ponto de partida.'));
    }
    aceitos.forEach(function (a) { grafo.appendChild(cartaoDoAchado(a)); });
    relatorio.appendChild(grafo);

    var barrou = el('details', 'bloco');
    barrou.open = recusados.length > 0;
    barrou.appendChild(el('summary', '', 'O que o código barrou (' + recusados.length + ')'));
    if (!recusados.length) barrou.appendChild(el('p', 'vazio', 'Nada foi barrado nesta análise.'));
    else barrou.appendChild(el('p', 'nota', 'A IA afirmou, mas o grafo não sustenta. Fica à mostra, riscado, com o motivo.'));
    recusados.forEach(function (a) { barrou.appendChild(cartaoDoAchado(a)); });
    relatorio.appendChild(barrou);

    var sug = el('section', 'bloco');
    sug.appendChild(el('h2', '', 'Só sugestão ao investigador'));
    sug.appendChild(el('p', 'nota', 'Não entra em rede nem em pedido ao juiz.'));
    if (!sugestoes.length) sug.appendChild(el('p', 'vazio', 'Nenhuma sugestão nesta análise.'));
    sugestoes.forEach(function (s) {
      var caixa = el('article', 'sugestao');
      var par = el('div', 'par');
      par.appendChild(el('span', 'tipo alerta', 'mesmo roteiro: só sugestão'));
      par.appendChild(evidencia(s.a));
      par.appendChild(el('span', '', 'e'));
      par.appendChild(evidencia(s.b));
      caixa.appendChild(par);
      caixa.appendChild(el('p', '', s.motivo));
      sug.appendChild(caixa);
    });
    relatorio.appendChild(sug);

    relatorio.hidden = false;
    titulo.focus();
  }

  /* ---------- o painel (relato ou rede) ---------- */

  function abrirPainel(titulo, quem) {
    quemAbriu = quem || null;
    painelTitulo.textContent = titulo;
    limpar(painelCorpo);
    painelCorpo.appendChild(el('p', 'vazio', 'Carregando…'));
    painel.hidden = false;
    painel.focus();
  }

  function fecharPainel(devolverFoco) {
    if (painel.hidden) return;
    painel.hidden = true;
    if (devolverFoco !== false && quemAbriu && document.contains(quemAbriu)) quemAbriu.focus();
    quemAbriu = null;
  }

  function buscar(caminho) {
    return fetch(caminho).then(function (resposta) {
      return resposta.json().then(function (corpo) { return { status: resposta.status, corpo: corpo }; });
    });
  }

  function falhaNoPainel(mensagem) {
    limpar(painelCorpo);
    painelCorpo.appendChild(el('p', 'vazio', mensagem));
  }

  function abrirBo(id, quem) {
    abrirPainel(id, quem);
    buscar('/api/bo/' + encodeURIComponent(id)).then(function (r) {
      if (r.status !== 200) { falhaNoPainel('Este BO não está entre os BOs carregados.'); return; }
      var bo = r.corpo;
      limpar(painelCorpo);
      painelCorpo.appendChild(el('p', 'meta', [bo.delegacia || 'delegacia não informada',
        String(bo.registrado_em || '').slice(0, 10) || 'sem data'].join(' · ')));
      painelCorpo.appendChild(el('p', 'relato', bo.texto));
      (bo.anexos || []).forEach(function (a) {
        var caixa = el('div', 'anexo');
        caixa.appendChild(el('b', '', NOME_DO_ANEXO[a.tipo] || 'Anexo'));
        caixa.appendChild(document.createTextNode(String(a.texto || '')));
        painelCorpo.appendChild(caixa);
      });
    }).catch(function () { falhaNoPainel('Não deu para abrir o BO.'); });
  }

  function lista(titulo, itens) {
    if (!itens.length) return;
    painelCorpo.appendChild(el('h3', '', titulo));
    var ul = el('ul');
    itens.forEach(function (t) { ul.appendChild(el('li', '', t)); });
    painelCorpo.appendChild(ul);
  }

  function abrirRede(id, quem) {
    abrirPainel('Rede ' + id, quem);
    buscar('/api/rede/' + encodeURIComponent(id)).then(function (r) {
      if (r.status !== 200) {
        if (r.status === 404) {
          // Sem a rota (ou sem a rede), o botão vira texto.
          var fixo = el('span', 'ev', id);
          if (quem && quem.parentNode) quem.parentNode.replaceChild(fixo, quem);
          quemAbriu = null;
        }
        falhaNoPainel('O resumo desta rede não está disponível.');
        return;
      }
      var rede = r.corpo, lig = rede.ligacoes || {};
      limpar(painelCorpo);
      painelCorpo.appendChild(el('p', 'meta', plural((rede.bos || []).length, 'BO', 'BOs') + ' · ' +
        plural(Number(lig.certas) || 0, 'ligação certa', 'ligações certas') + ' · ' +
        plural(Number(lig.provaveis) || 0, 'provável', 'prováveis') + ' · ' +
        plural(Number(lig.comprovadas) || 0, 'comprovada', 'comprovadas')));
      lista('BOs da rede', [(rede.bos || []).join(', ')].filter(Boolean));
      lista('Identificadores centrais', (rede.identificadores_centrais || []).map(function (i) {
        return i.id + ' (' + (i.bos || []).join(', ') + ')';
      }));
      lista('Dados genéricos, que não ligam', rede.genericos_que_nao_ligam || []);
      lista('O que o grafo não juntou', (rede.travas || []).map(function (t) {
        return t.a + ' e ' + t.b + ' (' + t.tipo + '): ' + semMarca(t.motivo);
      }));
    }).catch(function () { falhaNoPainel('Não deu para abrir a rede.'); });
  }

  /* ---------- início ---------- */

  Array.prototype.forEach.call(form.elements.tipo, function (r) { r.addEventListener('change', trocarTipo); });
  texto.addEventListener('input', contar);
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    erro.hidden = true;
    var pedido = pedidoDoFormulario();
    if (pedido) analisar(pedido);
  });
  $('painel-fechar').addEventListener('click', function () { fecharPainel(true); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') fecharPainel(true); });
  trocarTipo();
  contar();

  buscar('/api/estado').then(function (r) {
    var estado = r.corpo || {};
    $('modo').textContent = estado.modo === 'ao_vivo' ? 'ao vivo: usa a API' : 'replay: só consultas gravadas';
    $('faixa-falso').hidden = !estado.agente_falso;
    consultas = Array.isArray(estado.consultas) ? estado.consultas : [];
    if (consultas.length) { botoesGravadas($('botoes-gravadas')); $('gravadas').hidden = false; }
    if (!estado.agente && !estado.agente_falso) mostrarErro(ERROS.agente_indisponivel);
  }).catch(function () {
    mostrarErro('Não deu para falar com o servidor. Abra esta página por python rodar.py ou python -m tela.servidor_web.');
  });
})();
