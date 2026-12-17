# Catálogo público e CORS

## Consulta de publicações

O Media Manager oferece `GET /api/v1/catalog` e `GET /api/v1/catalog/{id}` sem credenciais. A leitura consulta a mesma tabela SQLite usada pelo painel. O SQL seleciona apenas `status='publicado'` e colunas públicas. O manifesto relativo pode ser combinado com a base do Origin ou com a de um Edge. O catálogo não transporta vídeo.

No ambiente de desenvolvimento, a API fica no Manager (porta padrão 8083). A validação usa um proxy local em 47089 que reúne a API e o caminho de mídia. Na VPS, o proxy HTTPS publica essas rotas no domínio do Origin desde o F04-DEPLOY. [Validação na VPS](validation.md#f04-deploy---validação-operacional)

~~~sh
curl -fsS 'http://127.0.0.1:8083/api/v1/catalog?limit=2'
curl -fsS 'http://127.0.0.1:8083/api/v1/catalog/ID_HEXADECIMAL_DA_MIDIA'
~~~

| Contrato | Semântica |
|---|---|
| `limit` | Inteiro de 1 a 100, padrão 20. |
| `after` | Último ID retornado da página anterior. IDs com 32 caracteres hexadecimais minúsculos. Omita na primeira consulta. |
| `items`, `next_after` | Lista em ordem crescente por ID, sem paginação por offset. `next_after` é `null` na última página. Catálogo vazio retorna `200` com lista vazia. |
| Item | `id`, `title`, `stream_type` (fixo ou adaptativo), `duration_seconds`, `segment_seconds`, `manifest_path` e `qualities` com uma entrada fixa ou duas a três representações ABR. `segment_seconds` é a duração **alvo**, não a duração de cada fragmento. |
| Qualidade | `profile`, `width` e `height` em pixels, `target_bitrate_kbps` do perfil, `average_bandwidth_bps` média efetiva dos segmentos, `bandwidth_bps` para pico e `segment_count`. Valores ausentes são `null`. O formato legado não mede pico. |
| Erros | `404` para detalhe inexistente, inválido ou fora de `publicado`. `422` para parâmetros de paginação inválidos. Erros da aplicação retornam JSON com `detail`. `405`, `429` e erros de gateway podem ter corpo padrão do Nginx. Clientes decidem pelo status. |

O cursor é um ponto na ordem dos IDs. Alterações no catálogo entre páginas podem aparecer ou ficar para a próxima leitura, conforme o ID. Use um snapshot identificado por execução para comparações científicas. A API entrega o título público e um caminho HLS relativo canônico. Registros administrativos, erros internos, nomes de upload e credenciais não fazem parte da resposta. Qualquer cliente pode enumerar títulos e URLs das mídias publicadas. Publique somente conteúdo destinado à leitura pública.

## Fronteiras e CORS

~~~mermaid
flowchart LR
    C[Cliente] -->|GET catálogo| P[Proxy do host]
    P -->|Somente as duas rotas públicas| M[Manager FastAPI]
    M -->|Consulta publicada| D[(SQLite existente)]
    C -->|GET manifesto e segmentos| P
    P --> O[Origin Nginx]
    O -->|Montagem somente leitura| V[(Volume HLS)]
~~~

- `media-manager/app/catalog.py` usa uma projeção de colunas e consulta parametrizada com cursor. Busca no máximo `limit + 1` linhas para calcular a próxima página. A migração da 04.2 preserva as linhas legadas.
- `media-manager/app/public_catalog.py` define os modelos públicos e converte métricas do legado. O router oferece GET para a lista e o detalhe. A API de escrita do painel mantém Basic Auth e a regra `X-MiniCDN-Action` com validação da origem.
- `origin/catalog-http.conf` define zonas de taxa/conexões, a origem exata de CORS do catálogo e o log JSON. `origin/catalog-location.conf` limita o proxy à lista e ao detalhe com ID validado. Compara a URI original à forma canônica, recusa outros métodos e descarta cabeçalhos e corpo que o cliente enviar. O cache do proxy fica desligado e as respostas incluem `Cache-Control: no-store`.
- O catálogo retorna `Access-Control-Allow-Origin` somente para `http://127.0.0.1:8090` no modelo, com `Vary: Origin` e sem permissão de credenciais. O navegador pode usar GET simples com `credentials: "omit"`. Os caminhos públicos não oferecem OPTIONS ou HEAD. Outros clientes HTTP continuam podendo ler os dados públicos.
- O Origin estático preserva CORS do Admin por `MANAGER_URL` e autoriza a origem explícita de `PORTAL_ORIGIN`. Expõe `ETag`, `Content-Range` e `Accept-Ranges`, com `Timing-Allow-Origin` para as origens permitidas. Os Edges mantêm sua configuração por `EDGE_PLAYER_ORIGIN`. Alinhe o endereço do portal em todos os pontos quando mudar de porta, host ou esquema.
- O limite inicial do catálogo é 5 requisições/s por IP com rajada de 8, até 4 conexões contabilizadas por IP e 16 no virtual host, com 429 para rejeição. Conexão upstream tem timeout de 2 s e, para leitura/envio, 3 s de inatividade. O log dedicado do proxy registra método, URI sem query, status, duração, request ID e decisões de limite. Mantenha a rotação dos logs do Nginx também para esse arquivo.

## Falhas e compatibilidade

A parada do Manager impede novas consultas de catálogo enquanto o Origin continua lendo o HLS publicado. O cliente pode distinguir falha de catálogo de uma lista vazia pelo status. Exibição de snapshot no portal ficará na 04.3. Um vídeo excluído sai do catálogo imediatamente após o início da remoção. Um Edge pode conservar objetos até o TTL ou limpeza explícita. HLS fixo e caminhos versionados continuam os mesmos. A extensão ABR é descrita abaixo.

Antes de qualquer implantação autorizada, revise a origem CORS permitida, instale os fragmentos do modelo em `/etc/nginx/minicdn`, valide sintaxe e compare o vhost Admin/ACME com o vigente. Mantenha o controle de atualização e rollback do manual da VPS. Remover o include de localização do catálogo do vhost Origin retira o acesso por esse proxy. Para remover as rotas da aplicação, volte também a revisão do Manager. [Manual de implantação](deployment-vps.md)

## Reproduzir localmente

~~~bash
run=/tmp/minicdn-catalog-$(date +%s)
bash tests/run_phase04_1.sh "$run"
~~~

O script usa as portas 47080, 47083 e 47089 e uma rede Compose própria com portas publicadas só em loopback. Gera senha e vídeos exclusivos do ensaio. Os volumes de mídia e catálogo são descartáveis no sentido de isolamento e ficam preservados após a parada. Cada comando longo tem timeout. O script encerra os contêineres de seu projeto também em falha ou ao receber HUP/INT/TERM, registra o inventário residual e salva logs no diretório de execução. Veja os resultados observados na [matriz](validation.md).

Referências das políticas do proxy e do navegador. [Limites de conexão do Nginx](https://nginx.org/en/docs/http/ngx_http_limit_conn_module.html) · [Proxy e timeouts do Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) · [CORS no Fetch Standard](https://fetch.spec.whatwg.org/#http-cors-protocol)

## Extensão ABR - 04.2

`manifest_path` termina em `master.m3u8` para `adaptive`. Cada item de `qualities` declara o perfil alvo, raster efetivo, taxa alvo, pico e média efetivos em bit/s e a contagem de segmentos. As mídias fixas continuam retornando `index.m3u8`, uma qualidade e pico nulo. Os estados privados continuam excluídos. Um cliente deve resolver `manifest_path` sobre o Origin ou o Edge selecionado, preservando a URI completa.

[Taxas e publicação](adaptive-hls.md)

## Capa opcional

Quando uma publicação tem capa, a lista e o detalhe incluem `thumbnail_path`. O formato é `/videos/<id>/<versão>/cover.jpg?v=<revisão>`. A revisão muda ao substituir a imagem. O cliente abre o caminho sobre o Origin que serviu o catálogo. O campo fica ausente em publicações sem imagem, inclusive legadas.

O Origin serve o JPEG separadamente com `Cache-Control: no-store`. As rotas HLS, as métricas de entrega e o cache dos Edges ficam independentes.
