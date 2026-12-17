# CDN Controller local

O Controller integra o FastAPI do portal e faz parte do plano de controle. O navegador recebe a rota e solicita HLS na porta local correspondente ao Edge. A entrada TCP do laboratório entrega a conexão ao Nginx sem interpretar o HTTP. O gerador usa a bridge interna para falar diretamente com o mesmo Nginx. Nenhum destes caminhos usa o backend FastAPI para transportar vídeo.

## Iniciar o laboratório

Use o Debian WSL2, Docker Compose, Python 3 e FFmpeg. Execute os comandos na raiz do repositório. As portas de loopback 8090, 47080, 47089, 47181 e 47182 precisam estar livres. O preset dos Edges que aponta para o Origin remoto fica fora do laboratório.

~~~bash
dc() { docker compose -p minicdn-controller-manual -f compose.loadgen.yml -f compose.controller.yml "$@"; }
export LOAD_FIXTURE=$(mktemp -d /tmp/minicdn-controller.XXXXXX)
PYTHONPATH="$PWD/media-manager" python3 tests/portal_fixture.py generate "$LOAD_FIXTURE" 00000000000000000000000000000044
chmod a+rX "$LOAD_FIXTURE"
chmod -R a+rX "$LOAD_FIXTURE/public"
bash scripts/loadgen-network.sh || exit 1
bash scripts/controller-network.sh || exit 1
dc config --quiet || exit 1
trap 'dc stop -t 8' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
dc up -d --build || exit 1
~~~

Confira os destinos efetivos antes de gerar carga. Só a entrada TCP pode publicar portas. Ambos os Edges devem apontar para o Origin da bridge interna.

~~~bash
test "$(docker network inspect --format '{{.Internal}} {{len .Containers}}' minicdn-loadgen-044_lab)" = 'true 7' || exit 1
test "$(docker network inspect --format '{{len .Containers}}' minicdn-controller-ingress)" = 1 || exit 1
for n in edge1 edge2; do
  test "$(dc exec -T "$n" printenv EDGE_UPSTREAM)" = http://origin || exit 1
  dc exec -T "$n" nginx -T | grep -F 'set $edge_origin "http://origin";' || exit 1
done
docker port "$(dc ps -q ingress)"
curl --max-time 3 -f -H 'X-MiniCDN-Control: 1' http://127.0.0.1:8090/api/edges
~~~

Abra [o portal local](http://127.0.0.1:8090) e escolha um vídeo. Use seleção automática de servidor e uma política. A qualidade automática continua sendo uma escolha independente feita pelo HLS.js. Origin direto continua disponível como referência manual. A aba Infraestrutura CDN mostra os dados coletados e o histórico de decisões. A disponibilidade inicial requer duas sondas bem-sucedidas.

~~~bash
dc exec -T generator python -m loadgen run scenarios/controller.json --run-id manual-045
dc exec -T generator python -m loadgen summarize /results/manual-045
export CONTROL_RESULTS=$(mktemp -d /tmp/minicdn-controller-results.XXXXXX)
dc cp generator:/results/manual-045/. "$CONTROL_RESULTS"
dc stop -t 8
trap - EXIT INT TERM
~~~

A CLI e a API do gerador permanecem disponíveis conforme o [manual da 04.4](loadgen.md). O cenário mistura quatro consumidores dirigidos com três automáticos. O plano congelado independe da política e do destino. O diário distingue `decision_id`, `session_id` e uma repetição do item por reatribuição em `route_retry`.

## Contrato e fronteiras

| Caminho | Função |
|---|---|
| `GET /api/edges` | Estado das sondas, caches, conexões, sessões, idade, janela e decisões recentes. |
| `POST /api/sessions` | Valida mídia, versão e perfil no catálogo local e reserva uma vaga. Retorna IDs, política, motivo, manifesto e base URL. |
| `POST /api/sessions/{id}/heartbeat` | Renova a reserva e registra estado iniciando, ativo ou pausado. |
| `POST /api/sessions/{id}/metrics` | Recebe até 12 amostras por lote e valida cada decisão atual. |
| `POST /api/sessions/{id}/reassign` | Tenta uma reatribuição em caso de indisponibilidade declarada. Exige o ID da atribuição vigente. |
| `DELETE /api/sessions/{id}` | Libera a carga e permite encerramento repetido. |
| `POST /api/observations` | Sondas do próprio caminho da classe navegador ou gerador. |

`Host`, `Origin`, contexto de navegação e `X-MiniCDN-Control` limitam chamadas da interface. O peer interno do gerador possui endereço fixo. A API controla tamanho e taxa de entrada, valida IDs e aceita somente nomes de destino previamente versionados. O Controller não usa CORS para conceder acesso externo. Nenhum identificador entra na URL da mídia, em headers de autenticação do Edge ou na cache key.

As duas bridges têm CIDR fixo e reutilizável. Só a entrada de loopback participa de ambas. O navegador usa 47181/47182, enquanto o gerador usa endereços internos fixos. O listener `stub_status` em 8091 aceita apenas o endereço interno do Controller. Os logs dos Edges montam volumes de leitura para o Controller, sem Docker socket. Uma CLI operacional pode obter CPU/RAM por `docker stats` nos serviços já identificados. Na interface, dados de recursos sem coletor contínuo ficam indisponíveis.

## Medição

| Fonte | Como medir e interpretar |
|---|---|
| `/healthz` | Processo Nginx. A sonda interna mede seu próprio trajeto; não testa o upstream. |
| `/_diag/media` | Corpo curto conhecido, servido pelo Origin e encaminhado pelo Edge com `proxy_cache off`. Exercita uma requisição pelo upstream local, sem tocar no corpus experimental. HIT de conteúdo ainda pode funcionar se a sonda sem cache falhar. |
| Sonda do navegador | O navegador faz GET diretamente na mesma porta publicada usada pelo HLS. A mediana inclui o caminho de loopback e a entrada TCP do laboratório. |
| Sonda do gerador | Usa o conector, semáforo, limite de admissão e caminho de dados do gerador. O evento `controller-probe` separa espera de semáforo e limitador da duração HTTP que alimenta o Controller. A espera no pool HTTP ainda pode afetar essa duração. O payload diagnóstico permanece separado dos bytes de mídia. |
| `stub_status` | Ativas, reading, writing, waiting e taxa por diferença entre contadores/intervalo. Inclui sondas e requisições administrativas ao listener. Regressão do contador indica reinício e torna a primeira taxa indisponível. Conexões incluem keepalive e não medem usuários. |
| Logs JSON | O leitor guarda inode e offset, trata truncamento e rotação, ignora inválidos e deduplica request IDs na janela. Em backlogs grandes lê até 256 KiB recentes por rodada. O cache hit ratio é HIT/GETs 200 elegíveis. Bytes dos corpos divididos pela janela dão vazão agregada. Estado de cache e throughput são observados, sem inferir capacidade restante. |
| Telemetria por classe | TTFB, total e falhas de tentativas. O navegador só envia sucesso confirmado na rede. Para o custo de vazão, entram segmentos HIT na mesma classe, perfil e faixa de tamanho, com pelo menos três observações por nó. MISS e HIT são distinguidos nos registros. |

A sonda padrão do Controller roda a cada 2 s, com janela de 10 s. Três falhas e dois sucessos alteram o estado de processo e de entrega. Amostras vencidas voltam a desconhecido. Falhas consecutivas da sonda da classe também podem excluir um caminho de seleção. A ausência de dados da classe não substitui a sonda interna por latência de usuário. Para a Fase 05, preserve a sonda junto do cliente e posicione eventuais enlaces antes do Edge no mesmo caminho dos objetos. Nenhuma emulação é aplicada pelo Controller.

## Algoritmos

A elegibilidade comum exige processo e diagnóstico de mídia disponíveis, catálogo recente com a versão e qualidade pedidas, destino autorizado e vaga. Os dois Edges têm o mesmo contrato HLS e o mesmo upstream local. A conferência de uma publicação vem do catálogo e a entrega de um objeto é medida pelo consumidor. Um único processo mantém as sessões e o histórico recente, e um reinício encerra essa geração de estado. O Controller evita sondar um manifesto do corpus para decidir.

- **Manual.** Restringe a escolha ao Edge pedido. Origin direto usa a referência manual do cliente.
- **Random.** Usa hash de seed e ordinal da decisão, com os candidatos ordenados. Registra ambos para reconstruir o sorteio.
- **Round Robin.** Usa cursor compartilhado, atualizado na mesma seção crítica da reserva.
- **Menor latência.** Compara a mediana de sondas do mesmo tipo e classe. Sem amostras comuns, usa Round Robin e registra o motivo.
- **Menor carga.** Compara sessões reservadas, iniciando, ativas e pausadas por capacidade configurada. O desempate segue o cursor.
- **Adaptativa.** Minimiza `S = 0,40 L + 0,30 C + 0,20 T + 0,10 E`. Custos de latência, carga e vazão são limitados ao intervalo [0,1]. Erro é falhas observadas por tentativas da classe, com amostra mínima. Quando faltar uma métrica a qualquer candidato, remove-se o custo daquela dimensão de todos e renormalizam-se os pesos disponíveis. A carga permanece aplicável, preservando uma decisão comparável.

As referências iniciais são 100 ms, 12 sessões por nó e 10 Mb/s de vazão por objeto comparável. O exemplo versionado é `portal/controller/config.example.json`. A variável `CONTROLLER_CONFIG_FILE` permite montar uma cópia validada no início do portal. São parâmetros fixos para o piloto e não foram otimizados cientificamente. A vazão é estimada por segmento útil recebido e não pelo agregado de um Edge ocupado. O custo de vazão é `1 - clip(goodput / referência)`. Cada decisão guarda candidatos, rejeições, medições brutas, custos, pesos aplicados, empate e motivo.

Por padrão, a sessão mantém afinidade com o Edge escolhido. Heartbeat padrão de 5 s renova TTL de 20 s. Expiração e encerramento liberam o nó. A reatribuição em falha é única e só aceita outro Edge elegível, sem rota automática ao Origin. A sessão preserva versão e representação fixa do gerador. No navegador, uma retomada reinicializa o HLS e registra posição pedida, posição observada e intervalo até voltar a reproduzir. A continuidade dessa retomada precisa de ensaio próprio.

## Reavaliação durante a reprodução

Na seleção automática adaptativa do navegador, fora de uma rodada experimental, o player pode habilitar a reavaliação contínua. O navegador consulta `/_diag/access` nos dois Edges. A rota `POST /api/sessions/{sid}/optimize` recebe as amostras e a decisão em uso. A presença de sessões diretas é registrada por `/api/presence`. A escolha do servidor é independente da seleção de qualidade pelo HLS.js.

Em `portal/controller/core.py`, `optimize` exige sessão ativa, dois caminhos elegíveis e saudáveis, capacidade no destino, duas observações válidas e pelo menos 15 s desde a atribuição anterior. O ganho de latência deve atingir simultaneamente 40 ms e 20% nas duas observações. Pelo critério de carga, o destino deve ter pelo menos três sessões a menos e ficar no máximo 15 ms acima da latência atual nas duas observações. Há um limite de oito otimizações por sessão.

O carregador associa cada requisição à rota vigente quando ela começou. Assim, uma resposta em trânsito continua atribuída ao servidor de origem daquela requisição. Os ensaios de seleção inicial descritos adiante têm outro protocolo.

## Perguntas para defesa

**Qual a diferença entre selecionar Edge e adaptar a qualidade?** A política de rota retorna o servidor da sessão. ABR escolhe uma representação de vídeo dentro da mesma publicação, com base no que o player observa.

**Por que uma reserva conta antes do primeiro fragmento?** Chamadas concorrentes disputam vagas antes de produzir telemetria de mídia. A decisão e a reserva usam a mesma trava para que a segunda chamada já observe a primeira.

**Por que o dashboard tem duas latências da mesma máquina?** A sonda do navegador percorre as portas de loopback e a entrada TCP. A do gerador percorre a rede interna. RTT de monitoramento e latência observada pelo consumidor têm fronteiras diferentes.

**Por que a adaptação pode ignorar vazão?** Um único MISS ou corpo pequeno não fornece comparação equivalente. A regra usa somente a dimensão que tenha amostras comparáveis em todos os candidatos e registra a renormalização.

[Definição oficial do stub_status](https://nginx.org/en/docs/http/ngx_http_stub_status_module.html) · [Lifespan do FastAPI](https://fastapi.tiangolo.com/advanced/events/) · [Validação da 04.5](validation.md#fase-045---cdn-controller)

O desenho inicial considerou uma redução sustentada de 20% no custo e um intervalo de 15 s entre trocas. Na implementação, o limiar percentual incide sobre a latência. O [ensaio D05](performance-stability.md#failover-em-reprodução-real) trata da retomada após falha.

## Ensaio complementar da 04.6

O failover limitado do gerador da 04.5 continua validado. No Chrome, o ensaio local de parada do Edge atribuído não confirmou retomada no alternativo dentro da janela. O D05 permanece experimental. A sonda de entrega sem cache pode tornar um Edge inelegível durante falha do Origin mesmo quando objetos já armazenados continuam acessíveis diretamente. O dashboard preserva essa distinção entre processo, entrega diagnóstica e observações do corpus. [Ensaio e limites](validation.md#d05--failover-dirigido-com-reprodução-real)

## Comparação local da 04.7

A condição científica R isola seleção inicial e afinidade. Seis sessões de fundo entram no Edge 01. Quatro automáticas usam a política do tratamento um segundo depois. A entrada temporal, o conjunto de objetos e a capacidade se mantêm equivalentes entre as cinco políticas dentro do bloco. O desenho reinicia o registro do Controller a cada execução e aquece os dois Edges. Leituras de `routing.json` mostram quais custos estavam disponíveis, sessões observadas, candidatos e o motivo da decisão. Consulte a [metodologia e tabelas](benchmark-report.md).


## Caminhos calibrados na 05.1

O diagnóstico de mídia do gerador usa o mesmo caminho do cliente Python. O caminho correspondente ao navegador entra pela mesma porta de loopback que o HLS. Ambos passam pelas filas NetEm quando o par selecionado pertence à classe cliente. A sonda sem cache atravessa também Edge-Origin. Os testes da 05.1 mantêm os pesos e as regras de roteamento. [Topologia e calibração](network-emulation.md)


## Streaming e observações durante uma agenda NetEm

A 05.2 mostra o perfil confirmado junto às informações do Controller. As latências, estados de entrega, sessões e decisões permanecem derivados das sondas e observações reais. Os perfis não escrevem latência artificial no algoritmo. A série arquivada conserva as classes interna, navegador e gerador e suas idades. [Enlace observado, janelas e limites](network-integration.md#medições-e-limites)
