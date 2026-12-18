// Restrições e índices do grafo do Rastro (docs/ARQUITETURA.md, "O grafo").
// Rodado na subida da API (api/esquema.py); rodar de novo não muda nada.
// Só restrições simples de unicidade: as compostas são do Neo4j Enterprise.
// Os nomes rastro_p2_* são os que rastro/policia/grafo.py já cria.

CREATE CONSTRAINT rastro_p2_bo_id IF NOT EXISTS FOR (n:BO) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_p2_identificador_id IF NOT EXISTS FOR (n:Identificador) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_p2_rif_id IF NOT EXISTS FOR (n:RIF) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_p2_pessoa_id IF NOT EXISTS FOR (n:Pessoa) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_contestacao_id IF NOT EXISTS FOR (n:Contestacao) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_envio_id IF NOT EXISTS FOR (n:Envio) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_rede_id IF NOT EXISTS FOR (n:Rede) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_comunicacao_coaf_id IF NOT EXISTS FOR (n:ComunicacaoCOAF) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_caso_id IF NOT EXISTS FOR (n:Caso) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_evento_id IF NOT EXISTS FOR (n:Evento) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_pedido_rif_id IF NOT EXISTS FOR (n:PedidoRIF) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_pedido_judicial_id IF NOT EXISTS FOR (n:PedidoJudicial) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_registro_id IF NOT EXISTS FOR (n:Registro) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_registro_seq IF NOT EXISTS FOR (n:Registro) REQUIRE n.seq IS UNIQUE;
CREATE CONSTRAINT rastro_auditoria_id IF NOT EXISTS FOR (n:Auditoria) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_trabalho_id IF NOT EXISTS FOR (n:Trabalho) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_conversa_id IF NOT EXISTS FOR (n:Conversa) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_usuario_id IF NOT EXISTS FOR (n:Usuario) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT rastro_usuario_email IF NOT EXISTS FOR (n:Usuario) REQUIRE n.email IS UNIQUE;

// a fila procura os trabalhos pendentes e em andamento na subida
CREATE INDEX rastro_trabalho_estado IF NOT EXISTS FOR (n:Trabalho) ON (n.estado);
