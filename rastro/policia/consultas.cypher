// Consultas prontas para o Neo4j Browser (http://localhost:7474), sobre o grafo da polícia.
// Subir o banco:  docker compose --env-file .env -f rastro/policia/docker-compose.neo4j.yml up -d
// e definir NEO4J_URI=bolt://localhost:7687 no .env. O grafo é gravado quando as redes são montadas.
// O Neo4j só guarda o que o redes.py decidiu: quem decide o que liga é o Python.

// 1. A rede da Ana inteira: os BOs da rede do BO-0001, as ligações, as travas e o que cada BO cita.
MATCH (a:BO {id: "BO-0001"})
MATCH (b:BO {rede: a.rede})-[r]-(x)
WHERE coalesce(r.fonte, "bo") <> "rif" AND NOT a:Sigiloso AND NOT b:Sigiloso AND NOT x:Sigiloso
RETURN b, r, x;

// 2. Que BOs citam esta conta (com o trecho de onde o dado saiu).
MATCH (b:BO)-[c:CITA]->(i:Identificador {id: "conta:AUR-0001-0045123-9"})
WHERE coalesce(c.fonte, "bo") <> "rif" AND NOT b:Sigiloso AND NOT i:Sigiloso
RETURN b, c, i;

// 3. O que o sistema viu e NÃO juntou: as travas (homônimo, vizinho, dado genérico)
//    e o aviso cpf_divergente, que não separa nada.
MATCH (a:BO)-[t:TRAVA]->(b:BO)
WHERE coalesce(t.fonte, "bo") <> "rif" AND NOT a:Sigiloso AND NOT b:Sigiloso
RETURN a, t, b;

// 4. As redes por tamanho.
MATCH (b:BO)
WHERE b.rede IS NOT NULL AND NOT b:Sigiloso
RETURN b.rede AS rede, count(*) AS bos
ORDER BY bos DESC, rede;

// 5. Ligações prováveis (a 1 dígito, com nome e banco compatíveis), para o investigador conferir.
MATCH (a:BO)-[l:LIGADO {tipo: "provavel"}]->(b:BO)
WHERE coalesce(l.fonte, "bo") <> "rif" AND NOT a:Sigiloso AND NOT b:Sigiloso
RETURN a.id AS bo_a, b.id AS bo_b, l.motivo AS motivo, l.trechos AS trechos
ORDER BY bo_a, bo_b;

// 6. Os identificadores que mais ligam BOs dentro de cada rede (as chaves e contas centrais).
//    Dado genérico (telefone ou e-mail de muitos BOs) não liga e fica de fora.
//    Chave Pix, telefone e e-mail contam juntos pelo valor, como no montar_redes:
//    a chave de um BO pode ser o telefone do golpista em outro.
MATCH (b:BO)-[c:CITA]->(i:Identificador)
WHERE b.rede IS NOT NULL AND NOT coalesce(i.generico, false)
  AND coalesce(c.fonte, "bo") <> "rif" AND NOT b:Sigiloso AND NOT i:Sigiloso
WITH b.rede AS rede, i.valor AS valor,
     CASE WHEN i.campo IN ["chave_pix", "telefone", "email"] THEN "contato" ELSE i.campo END AS espaco,
     i.campo AS campo, b
ORDER BY campo
WITH rede, espaco, valor, collect(DISTINCT campo) AS campos, count(DISTINCT b) AS bos
WHERE bos >= 2
RETURN rede, campos, valor, bos
ORDER BY bos DESC, rede, valor;

// 7. Ligações só no relato (sem comprovante nos dois BOs).
MATCH (a:BO)-[l:LIGADO {comprovada: false}]->(b:BO)
WHERE coalesce(l.fonte, "bo") <> "rif" AND NOT a:Sigiloso AND NOT b:Sigiloso
RETURN a.id AS bo_a, b.id AS bo_b, l.tipo AS tipo, l.motivo AS motivo
ORDER BY bo_a, bo_b;

// As consultas 8 a 13 são para uso restrito na instalação da polícia.
// No Neo4j Community, :Sigiloso é só uma convenção, sem controle de acesso
// nem registro de quem lê. Por isso, RASTRO_NEO4J_RIF fica desligado na demo.
// Para um teste local, após montar as redes dos BOs, grave o RIF com:
// RASTRO_NEO4J_RIF=1 python -m rastro.policia.grafo_rif saidas/rifs.json

// 8. O caminho da Ana: BO → conta laranja → RIF → conta central, uma pista nova.
MATCH p = (:BO {id: "BO-0001"})-[:CITA]->(:Conta)<-[:CONTA_DO_RIF]-(:RIF:Sigiloso)
          -[:CONTRAPARTE {achado: "pista_nova"}]->(:Conta)
RETURN p;

// 9. O caminho pelas arestas de fluxo do mesmo RIF, até 3 saltos.
MATCH p = (:BO {id: "BO-0001"})-[:CITA]->(:Conta)-[:ENVIOU_PARA*1..3]->(central:Conta)
WITH p, central, relationships(p)[1..] AS f
WHERE NOT (central)<-[:CITA]-(:BO) AND all(a IN f WHERE a.rif = head(f).rif)
RETURN p, any(a IN f WHERE a.hipotese) AS hipotese;

// 10. Contas centrais que recebem de várias laranjas na mesma rede, no mesmo RIF.
MATCH (b:BO)-[:CITA]->(l:Conta)<-[:CONTA_DO_RIF]-(r:RIF)-[:CONTRAPARTE]->(central:Conta)
MATCH (l)-[f:ENVIOU_PARA]->(central)
WHERE b.rede IS NOT NULL AND f.rif = r.id
RETURN b.rede AS rede, r.id AS rif, central.id AS conta_central,
       count(DISTINCT l) AS laranjas, count(DISTINCT CASE WHEN f.hipotese THEN l END) AS hipoteticas
ORDER BY laranjas DESC, rede, rif, conta_central;

// 11. Pistas novas e reforços para os BOs da rede atual da Ana.
MATCH (a:BO {id: "BO-0001"}), (r:RIF)-[:SOBRE]->(b:BO)
WHERE b = a OR b.rede = a.rede
MATCH (r)-[x]->(n)
WHERE x.achado IS NOT NULL AND (x.achado <> "reforco" OR EXISTS {
    MATCH (origem:BO)
    WHERE origem.id IN x.bos AND (origem = a OR origem.rede = a.rede)
})
RETURN DISTINCT r.id AS rif, x.achado AS achado, type(x) AS relacao, n.id AS alvo
ORDER BY achado, alvo;

// 12. A trava do homônimo: o nome não liga a pessoa do RIF ao BO.
MATCH p = (:RIF)-[:TRAVA {tipo: "homonimo"}]->(:BO)
RETURN p;

// 13. A visão sem RIF: a rede da Ana só mostra o que os BOs citam.
MATCH (a:BO {id: "BO-0001"}), (b:BO)-[r]-(x)
WHERE (b = a OR b.rede = a.rede) AND coalesce(r.fonte, "bo") <> "rif" AND NOT x:Sigiloso
  AND NOT a:Sigiloso AND NOT b:Sigiloso
RETURN b, r, x;
