// Consultas prontas para o Neo4j Browser (http://localhost:7474), sobre o grafo da polícia.
// Subir o banco:  docker compose --env-file .env -f rastro/policia/docker-compose.neo4j.yml up -d
// e definir NEO4J_URI=bolt://localhost:7687 no .env; o grafo é gravado quando as redes são montadas.
// O Neo4j só guarda o que o redes.py decidiu: quem decide o que liga é o Python.

// 1. A rede da Ana inteira: os BOs da rede do BO-0001, as ligações, as travas e o que cada BO cita.
MATCH (a:BO {id: "BO-0001"})
MATCH (b:BO {rede: a.rede})-[r]-(x)
RETURN b, r, x;

// 2. Que BOs citam esta conta (com o trecho de onde o dado saiu).
MATCH (b:BO)-[c:CITA]->(i:Identificador {id: "conta:AUR-0001-0045123-9"})
RETURN b, c, i;

// 3. O que o sistema viu e NÃO juntou: as travas (homônimo, vizinho, dado genérico)
//    e o aviso cpf_divergente, que não separa nada.
MATCH (a:BO)-[t:TRAVA]->(b:BO)
RETURN a, t, b;

// 4. As redes por tamanho.
MATCH (b:BO)
WHERE b.rede IS NOT NULL
RETURN b.rede AS rede, count(*) AS bos
ORDER BY bos DESC, rede;

// 5. Ligações prováveis (a 1 dígito, com nome e banco compatíveis), para o investigador conferir.
MATCH (a:BO)-[l:LIGADO {tipo: "provavel"}]->(b:BO)
RETURN a.id AS bo_a, b.id AS bo_b, l.motivo AS motivo, l.trechos AS trechos
ORDER BY bo_a, bo_b;

// 6. Os identificadores que mais ligam BOs dentro de cada rede (as chaves e contas centrais).
//    Dado genérico (telefone ou e-mail de muitos BOs) não liga e fica de fora.
MATCH (b:BO)-[:CITA]->(i:Identificador)
WHERE b.rede IS NOT NULL AND NOT coalesce(i.generico, false)
WITH b.rede AS rede, i, count(b) AS bos
WHERE bos >= 2
RETURN rede, i.campo AS campo, i.valor AS valor, bos
ORDER BY bos DESC, rede, valor;

// 7. Ligações só no relato (sem comprovante nos dois BOs).
MATCH (a:BO)-[l:LIGADO {comprovada: false}]->(b:BO)
RETURN a.id AS bo_a, b.id AS bo_b, l.tipo AS tipo, l.motivo AS motivo
ORDER BY bo_a, bo_b;
