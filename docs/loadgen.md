
# Gerador HTTP de clientes virtuais

O gerador usa Python 3.13 e aiohttp 3.14.5. Uma tarefa assíncrona representa cada consumidor. CLI e API executam o mesmo Run, validam o mesmo Scenario e usam o mesmo Transport. A API escuta em 127.0.0.1:8110 dentro do contêiner e é operada com docker compose exec. O portal sinaliza que o motor está disponível e deixa o painel de controle para a integração posterior.

## Laboratório e operações

O Compose do laboratório fixa o upstream dos Edges em http://origin, cria caches próprios e só conecta os serviços à bridge interna. O gerador usa a lista origin, edge-01 e edge-02 e um resolvedor com os endereços desse laboratório. O catálogo HTTP de teste fornece as duas publicações sintéticas em duas páginas. O Origin e ambos os Edges servem o HLS com a configuração Nginx do projeto. A lista compartilhada dos Edges que usam a VPS fica fora do laboratório.

Para a validação consolidada, no Debian WSL2, confira Docker e Compose e execute em um diretório de evidências novo:

~~~bash
docker version
docker compose version
timeout -k 65s 9m bash tests/run-phase04-4.sh "/tmp/carga-044-$(date +%s)"
~~~

O executor verifica a sub-rede, cria o corpus sintético, constrói a imagem fixada e sobe serviços exclusivos. Reutiliza somente a bridge interna dedicada quando os rótulos, o CIDR e a ausência de endpoints forem confirmados. Confere upstreams, interfaces e ausência de portas publicadas antes da carga. Reúne saídas e encerra a infraestrutura, inclusive após falha. A mídia, os caches do laboratório e os artefatos ficam preservados.

Para uso interativo, use a configuração do laboratório e o mesmo projeto nas invocações. Prepare os dois VOD sintéticos em um diretório de trabalho novo. Execute os blocos abaixo no mesmo Bash em Debian WSL2, com Python 3 e FFmpeg disponíveis para gerar os fixtures.

~~~bash
dc() { docker compose -p minicdn-loadgen-manual -f compose.loadgen.yml "$@"; }
export LOAD_FIXTURE=$(mktemp -d /tmp/minicdn-loadgen.XXXXXX)
PYTHONPATH="$PWD/media-manager" python3 tests/portal_fixture.py generate "$LOAD_FIXTURE" 00000000000000000000000000000044
chmod a+rX "$LOAD_FIXTURE"
chmod -R a+rX "$LOAD_FIXTURE/public"
bash scripts/loadgen-network.sh || exit 1
dc config --quiet || exit 1
trap 'dc stop -t 7' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
dc up -d --build || exit 1
~~~

Confira a rede e ambos os upstreams. Use sempre o projeto que corresponde ao corpus local e confira que as portas Docker ficam vazias.

~~~bash
test "$(docker network inspect --format '{{.Internal}} {{len .Containers}}' minicdn-loadgen-044_lab)" = 'true 5' || exit 1
for svc in origin edge1 edge2 generator catalog; do
  id=$(dc ps -q "$svc") || exit 1
  test "$(docker inspect --format '{{len .NetworkSettings.Networks}}' "$id")" = 1 || exit 1
  bindings=$(docker port "$id") || exit 1
  test -z "$bindings" || exit 1
done
for n in edge1 edge2; do
  test "$(dc exec -T "$n" printenv EDGE_UPSTREAM)" = http://origin || exit 1
  dc exec -T "$n" nginx -T | grep -F 'set $edge_origin "http://origin";' || exit 1
done
~~~

### Execução congelada e análise

Defina um ID novo para cada execução. O replay recompila o plano e exige igualdade com o trace fornecido antes de emitir demanda. O destino pode mudar entre as condições. O trace conserva mídia, versão, sequência, EXTINF, representação, chegada e instantes planejados relativos ao começo da demanda.

~~~bash
dc exec -T generator python -m loadgen run scenarios/one.json --run-id manual-um
dc exec -T generator python -m loadgen run scenarios/ten.json --run-id manual-dez
dc exec -T generator python -m loadgen run scenarios/ten-replay.json --run-id manual-replay \
  --trace-in /results/manual-dez/trace.json
dc exec -T generator python -m loadgen summarize /results/manual-dez
export LOAD_OUTPUT=$(mktemp -d /tmp/minicdn-results.XXXXXX)
dc cp generator:/results/manual-dez "$LOAD_OUTPUT/"
~~~

### Execução exploratória

~~~bash
dc exec -T generator python -m loadgen ctl start manual-exploratorio --value scenarios/exploratory.json
dc exec -T generator python -m loadgen ctl status manual-exploratorio
dc exec -T generator python -m loadgen ctl add-group manual-exploratorio --group segundo --value scenarios/additional-group.json
dc exec -T generator python -m loadgen ctl resize manual-exploratorio --group principal --value 2
dc exec -T generator python -m loadgen ctl stop-group manual-exploratorio --group segundo
dc exec -T generator python -m loadgen ctl cancel manual-exploratorio
dc stop
trap - EXIT INT TERM
~~~

O POST de início é idempotente para o mesmo ID e cenário no servidor ativo. GET consulta estados. PUT/PATCH/DELETE em /runs/{run}/groups/{group} iniciam, redimensionam e encerram o grupo. DELETE em /runs/{run} cancela a execução e aguarda tarefas e conexão. Uma trava no volume impede execução simultânea pela CLI e pela API do mesmo contêiner. Os artefatos mantêm os eventos finalizados entre reinícios. Travamentos abruptos podem deixar somente o diário de tentativas já gravado. Use cancelamento explícito para encerrar uma exploração e stop para parar seus contêineres.

## Do manifesto à agenda

1. A preparação consulta o catálogo pela mesma API pública e fixa ID, versão e layout canônico. O master referencia duas ou três qualidades, e a mídia VOD tem ENDLIST e segmentos nomeados. O gerador aceita seleção fixa em ABR e rejeita playlists ao vivo, chaves, URIs externas e referências imprevistas. A leitura de mídia usa blocos de 16 KiB e SHA-256 incremental.
2. A preparação consulta playlists no Origin local, fora da janela de demanda. GET de master, playlist filha e segmentos entra no plano de cada consumidor conforme a mídia. As playlists entregues na execução devem ter o mesmo SHA-256 da preparação. O cliente não aquece os Edges nessa preparação.
3. Ritmado agenda segmento k em chegada + max(0, soma dos EXTINF anteriores − prefetch). O cliente usa relógio monotônico e mede o atraso até a admissão do GET. O envio na conexão e a espera pelo pool têm campos próprios. Saturação depende da conclusão da tentativa anterior, por isso o trace conserva a ordem e a agenda causal, com prazo absoluto indisponível. Saturação inicia o próximo objeto após o anterior, sujeita aos limites. Rajada usa ondas de intervalo fixado para consumidores com chegada comum. Misto sorteia mídia/qualidade por cliente com uniforme ou Zipf sobre a ordem de assets. Dirigido usa a mesma política temporal com fonte fixa. Esses modos medem entrega HTTP.
4. Chegada simultânea, gradual ou aleatória com seed define a primeira oportunidade por cliente. Redução seleciona os maiores IDs da coorte, aguarda o cancelamento e grava os IDs. IDs só aumentam. Os estados de tarefas distinguem iniciando, ativo, concluído, cancelado e falha. Loop é opt-in e sempre enfrenta limites por sessão e por execução. Os clientes deixam de emitir carga ao terminar a mídia ou atingir um limite. Uma exploração sem tarefas pode continuar aceitando comandos somente até o deadline global.
5. O trace congela os objetos e os instantes de demanda. O destino `automatic` requer o overlay local do Controller. A representação permanece fixa para medir entrega HTTP.

## Dados e denominadores

- trace.json contém as intenções congeladas. requests.jsonl é o diário por tentativa. requests.json e requests.csv são consolidações dos mesmos registros. IDs de demanda ligam retries, planilha e plano. planned_ms marca o prazo, started_ms a admissão e wire_started_ms o instante de envio dos cabeçalhos observado pelo aiohttp. pool_ms separa a espera posterior por conexão. O par demand_id e attempt identifica a tentativa mesmo quando X-Request-ID fica indisponível. Intenções sem primeira tentativa entram em unrequested_planned.
- manifest.json inclui cenário e limites, janela monotônica, hashes de trace, estado e volume admitido. events.json guarda ações exploratórias. clients.json registra o desfecho de cada tarefa. resources.json registra CPU acumulada do processo, RSS e atraso do loop a cada 250 ms, quando amostrado. A RSS máxima no manifesto é a máxima do processo, com escopo cumulativo para API que aceita vários runs.
- O relógio de corpo começa na primeira leitura de bytes e termina no fim da resposta. headers_ms registra a chegada dos cabeçalhos após a admissão. first_body_ms é o TTFB observado na primeira leitura de corpo, incluindo espera pelo pool quando houver. body_bps e total_bps dividem os bits úteis respectivamente pelo intervalo de corpo e pelo tempo total. A taxa agregada divide a soma dos bits de tentativas bem-sucedidas pela janela de demanda. O resolvedor do aiohttp é medido quando consultado. O laboratório usa HTTP e TLS fica nulo. DNS real não faz parte deste resolvedor local.
- requests_per_second e error_percent usam tentativas admitidas na janela de demanda. Falha exclui cancelamento voluntário e o resumo fornece retries e cancelamentos separadamente. Os percentis são nearest-rank para amostras bem-sucedidas. A preparação é excluída das métricas de demanda e continua nos arquivos brutos. O hit ratio usa respostas 200 elegíveis com estado HIT/MISS/EXPIRED/REVALIDATED/STALE/UPDATING. O byte hit ratio usa o corpo das mesmas respostas. BYPASS, DISABLED, NONE e indeterminado ficam separados. O ID HTTP permite reconciliar com logs em campanha futura.
- O teto global de `timeout_s` e `retries` se aplica por tentativa e por item de demanda, respectivamente. Cada entrada em `destinations` pode reduzir esses valores. `timeout_budget_s` e `retry_limit` registram os valores efetivos, inclusive em falhas. Bibliotecas e kernel podem ter dados em trânsito antes da interrupção da leitura. A configuração impõe limites de clientes, conexões adquiridas, taxa, bytes e duração. Timeouts e redirects têm estado explícito. No aiohttp fixado, o retry implícito da conexão é desativado.

~~~json
{
  "timeout_s": 4,
  "retries": 1,
  "destinations": {
    "edge-01": { "timeout_s": 2, "retries": 0 }
  }
}
~~~

O limite de bytes contabiliza o que a aplicação leu.

Pergunta para a defesa. Por que o modo ritmado usa EXTINF e relógio monotônico? Um sono após cada download acumularia o tempo de resposta no calendário pretendido. O relógio fixo torna o atraso observável.

Pergunta para a defesa. Por que o número de MISS não é offload exato? Revalidação, lock, erros, retries e tamanho do corpo separam as contagens. Para comparar economia, reconcilie demanda e logs do Origin em janelas equivalentes.

[Validação da 04.4](validation.md#fase-044--gerador-http) · [Rastreamento no aiohttp 3.14.5](https://docs.aiohttp.org/en/v3.14.5/tracing_reference.html)

## Roteamento pelo Controller da 04.5

O overlay local habilita `destination: "automatic"` e a escolha de `policy` por grupo. As opções são `adaptive`, `least-load`, `least-latency`, `round-robin` e `random`. Grupos dirigidos continuam funcionando e, no overlay, registram sessões manuais. A qualidade permanece fixa. As reservas concorrentes respeitam o teto local do destino antes de cada atribuição ou troca. As requests mantêm a fonte realmente usada e os IDs de sessão/decisão. O trace preserva a demanda sem acrescentar rota. [Cenário e operação](controller.md#iniciar-o-laboratório)

## Runner da 04.6

O Runner consulta o motor existente. `plan_only` produz o trace sem lançar consumidores. A execução congelada recompila e confere a igualdade do trace. As operações exploratórias usam a API ativa pela ponte stdio fixa. O host Runner é quem administra o projeto isolado. [Cenários e histórico](experiment-lab.md)

## Reprodução independente em campanhas

`scripts/benchmarks/campaign.py` usa a fila tipada do Runner e mantém uma rodada por execução para randomizar A/B/C/D. O gerador revalida o trace independente da política. No protocolo R, a demanda ainda é congelada, mesmo que o destino efetivo dependa da decisão do Controller. A coleta distingue `automatico` e `dirigido`. Taxa da janela, vazão por objeto e bitrate codificado continuam sendo campos distintos. [Protocolo](benchmark-protocol.md)
