# Implementação da Mini-CDN

O Media Manager publica a mídia e o Nginx atende as requisições HLS. No portal, `portal/static/portal.mjs` coordena a sessão e `portal/static/network.mjs` associa os objetos às rotas. O [Controller](controller.md) seleciona os Edges. O [gateway de apresentação](../public/README.md) usa `public/gateway.py` para supervisionar os processos e `public/gateway_config.py` para definir os destinos e as permissões.

## Arquivos das campanhas complementares

Os caminhos abaixo partem da raiz do repositório. Os identificadores dos protocolos e os sufixos dos executores distinguem as revisões usadas em cada coleta.

| Campanha ou medição | Arquivos | Relação com o experimento |
|---|---|---|
| [W2 e ABR](adaptive-hls.md#protocolo-w2) | [experiment_w2.py](../scripts/experiment_w2.py) e `scripts/abr_*collect*.py` | O Runner importa o módulo de preparo e demanda. Os exportadores preservam as tentativas de G1, G2, H e I. |
| W6+ | [Pilotos e campanhas](../scripts/campaigns/w6/) | Os pilotos reutilizam a referência de ABR. A campanha e sua retomada utilizam os registros do preparo de 120 s. |
| Seleção de nós | `scripts/routing_*.py` | Os executores de lote e retomada compartilham módulos com a campanha de roteamento. |
| [Tempo de início](tempo-de-inicio.md) | `scripts/startup_*.py` e `portal/static/startup-*` | Os arquivos de corpus identificam os objetos da medição. Os segmentos de vídeo ficam fora do repositório. |

### Pilotos e campanha W6+

Os seis executores em `scripts/campaigns/w6/` usam o diretório de trabalho para localizar `scripts/`. A execução pressupõe a raiz do projeto como diretório corrente e o Runner normal parado. Nos registros históricos que citam apenas o nome do arquivo, o caminho atual corresponde a esse nome precedido por `scripts/campaigns/w6/`.

Os pilotos `w6_piloto.py`, `w6_piloto_v2.py` e `w6_piloto_v3.py` dependem do driver histórico `hot-browser-w6-native-cdp.cjs` do acervo acadêmico externo. A segunda revisão sincroniza o catálogo com a disponibilidade do navegador. A terceira registra falhas do player e do plano de controle.

Os executores `w6_campanha.py` e `w6_campanha_v2.py` correspondem às revisões da campanha. A retomada com `w6_campanha_v3_retomada.py` exige o diretório da execução interrompida em `--resume-from`. Os arquivos de saída continuam nos diretórios `w6mais-piloto-*` e `w6mais-campanha-*` na pasta pessoal. Esses auxiliares dependem de artefatos anteriores e não participam da inicialização do portal.

## Configuração e entrada da aplicação

| Arquivo e símbolo | Responsabilidade |
|---|---|
| `compose.yml` | Conecta portas, processos, rede e volumes. O Origin pode iniciar antes do Manager. Sua montagem de mídia tem `nocopy` e é somente leitura. O Manager tem um vCPU, 768 MiB, limite de 96 processos e usuário 10001. |
| `media-manager/Dockerfile` | Copia o FFmpeg e o ffprobe estáticos para a imagem Python e prepara diretórios com as permissões esperadas pelo Docker e instala dependências fixadas. HLS.js é baixado no build com versão fixa, verificado por SHA-512 e servido localmente com a licença. O build de FFmpeg é referenciado por versão e digest e inclui seu inventário de bibliotecas em `/opt/ffmpeg/versions.json`. [Projeto static-ffmpeg](https://github.com/wader/static-ffmpeg) |
| `app/config.py` · `Settings` | Valida variáveis na inicialização, incluindo URLs públicas, limites numéricos e a restrição de um trabalhador. `PROFILES` define resolução máxima e bitrate alvo por opção. |
| `app/main.py` · `lifespan` | Confere que as duas áreas de mídia compartilham o filesystem, abre o catálogo, reconcilia tarefas e inicia a thread. `health` faz uma consulta SQL curta. |
| `app/security.py` · `require_admin`, `require_mutation` | HTTP Basic compara usuário e senha em tempo constante. POST e DELETE exigem `X-MiniCDN-Action: 1`. Um `Origin` presente deve coincidir exatamente com `MANAGER_URL`. O Manager não oferece CORS administrativo. |
| `app/uploads.py` · `receive_upload`, `UploadParts` | Cada bloco ASGI alimenta o parser multipart. Conta bytes totais e do arquivo separadamente, aplica tempo limite e consulta espaço antes de gravar. Ignora o nome original ao determinar o caminho. |

O título tem até 120 caracteres visíveis. A API aceita um arquivo MP4 com vídeo subsequente validado pelo `ffprobe`. O espaço bruto é reservado antes de cada escrita. O tamanho do multipart tem margem de 64 KiB sobre o limite do arquivo. Até quatro tarefas recebem espaço na fila pelo padrão. A senha fica no ambiente do contêiner, acessível a quem administra o Docker. Os estáticos podem ser lidos sem login e carregam apenas a lógica do painel.

## Contrato HTTP

| Método e caminho | Resultado |
|---|---|
| `GET /healthz` | 200 e estado do catálogo. |
| `GET /` | HTML após o desafio Basic Auth. |
| `POST /api/media` | Multipart com `title`, `file` e, opcionalmente, `profile` e `segment_seconds`. 202 com `id`, `status` e `status_url`. |
| `GET /api/media` | Lista administrativa, mais recente primeiro. |
| `GET /api/media/{id}` | Estado e metadados. `hls_url` tem valor em `publicado`. |
| `DELETE /api/media/{id}` | 204 após a retirada de um item publicado ou falho. 409 durante upload, espera ou conversão. |

As mutações retornam erros em `detail`. O desfecho da inspeção assíncrona aparece em `error` na tarefa. `400` cobre vazio ou formulário inválido, `401/403` cobre credenciais e origem, `408` cobre timeout de upload, `413` o tamanho, `422` os valores de perfil ou identificador, `429` a fila e `507` espaço ou falha de escrita.

## Estado, conversão e publicação

1. `Catalog.reserve` usa `BEGIN IMMEDIATE` para contar e reservar espaço na fila atomicamente. `Catalog.claim` seleciona a tarefa mais antiga em `aguardando` e muda para `processando` sob a mesma transação. Cada operação abre sua conexão SQLite. Um lock do processo serializa as operações curtas da API e do trabalhador, incluindo o fechamento da conexão. O catálogo usa rollback journal e parâmetros SQL para valores. O lock de volume em `storage.py` limita a um Manager ou backup por vez.
2. `probe` força o demuxer MOV/MP4 com entrada local, desativa referências externas do contêiner, exige uma faixa de vídeo usável e valida duração e dimensões. A conversão seleciona o primeiro vídeo que não é capa e o primeiro áudio, quando presente.
3. `ffmpeg_command` produz H.264/yuv420p e AAC opcional. Mantém proporção com dimensões pares, não amplia o quadro de entrada e ajusta para 30 fps. Os perfis têm tetos 640×360, 854×480 e 1280×720 e alvos 0,8, 1,4 e 2,5 Mb/s. O AAC tem alvo de 128 kb/s. Controle VBV usa `maxrate` e buffer de dois segundos no bitrate alvo. O GOP usa 30 × duração alvo, com keyframes forçados e troca de cena desativada. O FFmpeg pode duplicar ou descartar quadros ao mudar o FPS. O último segmento pode ser mais curto.
4. `transcode` monitora os segundos reais em `out_time_us`, prazo, parada e espaço. Os valores vêm de pipes separados. O código guarda no máximo os primeiros 4 KiB de stderr para identificar categorias conhecidas. O catálogo e a emissão de logs recebem apenas rótulos reconhecidos e o código de saída. `inspect_hls` exige VOD fechado, entradas relativas de nome permitido, duração positiva e segmentos existentes e não vazios.
5. `Jobs.process` persiste os metadados, grava `publicando` com os metadados, move o diretório inteiro com `rename` e marca `publicado`. `Jobs.recover` compara o catálogo e o disco após reinício. Uma versão completa que já passou pelo rename pode ser preservada caso falte apenas a atualização SQL. Staging de conversão interrompida continua sendo limpo e a tarefa pede reenvio do original. Após validar o catálogo, `Jobs.quarantine_orphans` compara os IDs e versões publicados com a árvore do Origin. Itens sem correspondência e resíduos `deleted-<id>` sem exclusão pendente são movidos atomicamente para `/media/staging/quarantine`, com identificação da origem e sufixo único. Uma publicação rejeitada na reconciliação fica preservada fora do Origin. Falhas transitórias de E/S são propagadas, evitando interpretar uma leitura indisponível como conteúdo inválido. A cópia bruta dura apenas até o término da tarefa.
6. `Jobs.finish_delete` retira o diretório público inteiro para staging e limpa arquivos e a linha. `removendo` é o estado interno que permite concluir a operação após interrupção. A URL inclui dois UUIDs hexadecimais e publicações posteriores recebem caminhos novos.

O catálogo calcula `bitrate` como oito vezes a soma dos bytes dos segmentos dividida pela soma das durações `EXTINF`. Isso inclui o empacotamento MPEG-TS. `bytes` soma também o manifesto. `width` e `height` vêm do primeiro segmento publicado.

## Nginx e navegador

`origin/nginx.conf` é um template resolvido pelo entrypoint oficial. O Nginx preserva as próprias variáveis ao substituir apenas `PLAYER_ORIGIN` e `ORIGIN_MAX_AGE`. O caminho público exige dois UUIDs e um dos nomes HLS permitidos. `disable_symlinks` impede que a requisição siga links dentro da árvore publicada. Objetos estão em `/media/public/videos`. O módulo estático fornece comprimento, ETag e Range. A configuração aplica `public, max-age=3600` em 200/206/304 e `no-store` em erros. O Origin registra JSON somente na localização HLS.

`static/panel.js` usa `XMLHttpRequest` para medir upload e consulta o catálogo com `fetch`. A rotina `play` escolhe HLS nativo quando disponível e HLS.js com Media Source Extensions nos demais casos compatíveis. O navegador busca os segmentos no Origin. Títulos e erros são inseridos como texto, e a remoção exige confirmação.

## Arquivos do repositório

~~~text
minicdn/
├── README.md
├── compose.yml, .env.example, .gitignore
├── origin/
│   └── nginx.conf, https-proxy.conf.example
├── media-manager/
│   ├── Dockerfile, requirements.txt, .dockerignore
│   ├── app/
│   │   ├── main.py, config.py, security.py, uploads.py
│   │   └── catalog.py, jobs.py, transcoder.py, storage.py, backup.py
│   ├── templates/index.html
│   └── static/panel.css, static/panel.js
├── scripts/
│   ├── generate-demo.sh
│   └── backup.sh
├── tests/
│   ├── smoke.py
│   ├── browser.cjs
│   ├── restore.py
│   ├── test_recovery.py, robustness.py
│   └── run_robustness.sh, disk_pressure.py
└── docs/
    ├── architecture.md, implementation.md, operations.md
    ├── decisions.md, validation.md, robustness-implementation.md
    └── CHANGELOG.md
~~~

A recuperação ampliada, as transições, o protocolo de restauração e os ensaios estão em [Implementação da Fase 01.1](robustness-implementation.md).

## Implementação dos Edges - Fase 03

| Arquivo | Responsabilidade |
|---|---|
| `compose.edges.yml` | Instâncias, rede, volumes, portas locais, health e limites. |
| `edges/15-edge.envsh` | Valida configuração e traduz os modos em valores Nginx antes do envsubst oficial. |
| `edges/nginx.conf.template` | Seleciona rotas HLS, filtra HTTP, configura upstream/TLS, cache, CORS e logs JSON. |
| `scripts/warm-edge.py` e `scripts/reset-edge-cache.sh` | Aquecem objetos por manifesto e limpam exclusivamente um volume Edge confirmado. |
| `tests/edges.py`, `tests/edge_fixture.py` e `tests/compose.edges-test.yml` | Geram um corpus HLS local, controlam TTL/falhas/atraso, validam cache/TLS e gravam evidência. |
| `tests/browser-edges.cjs` | Exercita HLS no navegador por meio de uma página descartável de teste. |

A composição de publicação continua independente. [Guia das diretivas e fluxo HTTP](edges.md)

## Catálogo público - 04.1

O módulo `public_catalog.py` fornece modelos, serialização e router próprios. `Catalog.public_page` e `Catalog.public_item` projetam colunas públicas no SQLite, sem duplicar a base ou migrar o esquema. O modelo HTTPS incorpora dois fragmentos Nginx restritos ao catálogo. O Origin mantém a montagem somente leitura e usa `PORTAL_ORIGIN` além da origem do Admin. [Implementação e diretivas](public-catalog.md)

## Módulos da Fase 04.2

| Arquivo | Símbolos e decisão |
|---|---|
| `app/transcoder.py` | `probe` lê duração e raster do MP4. `encode_hls` limita vida útil do FFmpeg, monitora espaço e limpa o processo ao sair. `ffmpeg_command` mantém o layout fixo e configura GOP uniforme em 30 fps. |
| `app/adaptive.py` | `eligible_profiles` seleciona resoluções distintas. `transcode_adaptive` executa uma representação por vez. `codec_and_raster`, `packet_boundaries` e `peak_rate` medem o resultado. `inspect_adaptive` confere o conjunto que o master referencia. |
| `app/catalog.py` | `Catalog.__init__` migra `user_version` em transação. A coluna `stream_type` distingue modalidades. `variants_json` guarda até três qualidades no registro durável. |
| `app/jobs.py` | `process` escolhe o encoder. `finish_publication` valida intenção, pasta e metadados antes de concluir. `inspect_version` confere o layout e coloca extras ABR em quarentena. |
| `app/backup.py` | `validate_restore` compara catálogo e arquivos. `restore(legacy_only=True)` aceita exclusivamente backup pré-migração validado, para execução do Manager antigo em volumes novos. |
| `app/public_catalog.py` | `public_representation` continua a resposta v1 fixa e representa ABR por master e uma lista de qualidades. |
| `static/panel.js` | `showMedia` apresenta progresso por perfil. `play` já sabe abrir qualquer manifesto permitido e mantém seleção adaptativa no HLS.js. |
| `origin/nginx.conf` e `edges/nginx.conf.template` | As regexes autorizam os caminhos exatos. `disable_symlinks` protege a pasta publicada e `proxy_cache_key` mantém a URI inteira em cada Edge. |

[Fluxo, cálculo de taxas e limitações](adaptive-hls.md)

## Módulos do portal

| Arquivo | Símbolo e responsabilidade |
|---|---|
| `compose.portal.yml` e `portal/Dockerfile` | Serviço independente, bind em loopback, filesystem somente leitura e biblioteca HLS.js 1.7.4 local, conferida por SHA-512. O build reaproveita as versões Python fixadas do projeto. |
| `portal/app.py` | `source` valida URL de cada fonte. `/config.json` publica o conjunto admitido e o middleware limita conexões em CSP. |
| `portal/static/network.mjs` | `getCatalog` atravessa páginas com timeout e valida cursores. `validateTarget` exige mesma fonte, mídia e versão. `observedLoader` lê o corpo diretamente e exporta métricas e metadados da entrega. |
| `portal/static/session.mjs` | `Session` aplica as definições de startup, interrupção, resolução, bitrate ponderado e exportação. `continuousBuffer` mede o intervalo ao redor da posição corrente. |
| `portal/static/portal.mjs` | `start` cria a sessão antes do primeiro GET. `bindFrames` combina tempo do fragmento e raster. `finish` encerra temporizadores, leitura e decodificação. |
| Nginx dos Edges e Origin | Os Edges configuram o cache downstream independentemente do cache interno. Timing-Allow-Origin dá visibilidade ao navegador. Na configuração do repositório, Origin e Edges expõem sua identificação de requisição em mídia HLS. |

[Definições, unidades e limitações](portal.md)

## Componentes da 04.4

| Arquivo | Responsabilidade |
|---|---|
| `generator/loadgen/scenario.py` | `Scenario` e `Group` validam versões, grupos, mídia, destinos e tetos de recursos. |
| `hls.py` | `catalogue`, `master` e `segments` fixam a coleção VOD, os caminhos relativos e os EXTINF antes da execução. |
| `engine.py` | `make_plan` planeja a demanda com seed e chegada. `Run.consume` usa uma tarefa por consumidor e `resize` preserva uma ordem determinística de cancelamento. |
| `http.py` | `Transport` administra rate limit, pool, streaming, tentativas e orçamento de bytes. O resolver fixo atua somente nos nomes do laboratório. |
| `report.py` | `summarize` calcula métricas das tentativas com denominadores definidos. `render` gera JSON e CSV a partir do diário. |
| `__main__.py` | A CLI e a API usam o mesmo motor. `ctl` conversa com a API pelo loopback do contêiner. |

Os manifestos ficam em memória somente na preparação e têm teto de 256 KiB cada. O vídeo segue em blocos com hash incremental. O plano congela sequência e representação e a janela mede quais tentativas foram possíveis. [Contratos, fórmulas e exemplos](loadgen.md)

## CDN Controller

| Arquivo | Responsabilidade |
|---|---|
| `portal/controller/api.py` | `identity` e `payload` validam o perímetro do controle. `lifespan` inicia e aguarda o coletor no shutdown. |
| `portal/controller/monitor.py` | `inspect_edge` lê saúde e status. `EdgeLog` acompanha inode, offset, duplicatas e janela. `catalogue` valida o snapshot paginado. |
| `portal/controller/core.py` | `reserve` e `select` reservam capacidade. `expire`, `leave` e `failover` mantêm a afinidade e liberam carga. |
| `portal/controller/policies.py` | `compare` seleciona dimensões comparáveis e normaliza custos. `pick` aplica a política e guarda candidatos e ordem de desempate. |
| `generator/loadgen/routing.py` | `Routing` chama o Controller, valida a rota, mantém limites reais por destinação e envia telemetria. `Run.consume` usa o transporte HLS existente. |
| `portal/static/controller.mjs` | Sondas do navegador, validação de rota, telemetria de transferência e cartões de infraestrutura. |
| `scripts/controller_ingress.py` | Encaminha conexões TCP a endereços do laboratório fixados em código. O relay tem limite de conexões e fechamento por sinal. |

[Políticas, fórmulas e exemplos](controller.md)

## Experiment Runner e interface integrada

| Arquivo | Responsabilidade |
|---|---|
| `portal/lab/contract.py` | Envelope do cenário, limites de segurança, comandos e gravação atômica. Os parâmetros do gerador são validados também pelo schema nativo. |
| `portal/lab/api.py` | API local com guardas de Host, Origin e contexto. Enfileira comandos, lê recibos e serve uma lista fechada de artefatos. |
| `scripts/experiment.py` | `Runner` adquire o lock, controla as fases, aquece o plano exato, aguarda cancelamento e restaura a seleção de cache. `serve --recover` reabre uma execução interrompida para encerrá-la como falha. |
| `scripts/experiment_docker.py` | Limita o Docker ao socket Unix local e ao projeto do workspace. Verifica topologia e usa a ponte stdio para a API HTTP loopback do gerador. Obtém CPU e RAM por ID do próprio projeto. |
| `scripts/experiment_records.py` | Verifica o corpus, reconcilia IDs, bytes e janelas, e condiciona offload à equivalência do trace e dos limites. |
| `generator/loadgen/engine.py` | Usa `plan_only` antes de emitir demanda e reutiliza os mesmos objetos na execução congelada. Publica estado, rotas e entrega efetivos por consulta. |
| `portal/static/lab.mjs` | Formulários, controle live, recibos e histórico. Renderiza dados de arquivos reais e rejeita comparações incompatíveis. |
| `portal/static/session.mjs` | `deliveryTotals` consolida somente amostras elegíveis de rede. As séries exportadas têm offsets monotônicos. |

## Diagnóstico dirigido da 04.6.1

- `edges/15-edge.envsh` deriva e valida a autoridade. `edges/nginx.conf.template` usa DNS dinâmico e mantém conexões HTTP/1.1 entre requisições de mídia. A chave do cache usa a URL original do upstream.
- `portal/static/portal.mjs::localAutomaticLoadPolicies` limita as retentativas no laboratório. `failover` para o carregamento antigo, solicita uma reatribuição e recria o player na mesma posição, preservando o identificador da sessão.
- `scripts/experiment_records.py::placement_key` identifica o mapeamento grupo-Edge. A interface o combina com a chave do trace para comparações de condições de Edge. [Decisões, fórmulas e evidências](performance-stability.md)

## Executor e análise de campanhas da 04.7

| Arquivo | Função |
|---|---|
| `scripts/benchmarks/corpus.py` | Gera três sinais, reutiliza as transcodificações fixa e ABR e grava hashes e metadados antes das medições. |
| `scripts/benchmarks/campaign.py` | Monta blocos pareados, congela seed, cenários e hashes, envia comandos ao Runner e registra resultados terminais. |
| `scripts/experiment.py` | Verifica topologia, aquece objetos, gira workers para limpar conexões ociosas, captura logs e restaura o cache ao final. |
| `scripts/benchmarks/qoe.py` e `player.cjs` | Preparam as quatro condições, abrem Chrome em perfil descartável e exportam o player observado. |
| `scripts/benchmarks/collect.py` | Empacota metadados e registros por run. Mídias e caches permanecem locais. |
| `scripts/benchmarks/analyze.py` e `plots.py` | Refazem as métricas a partir dos brutos, mantêm agregados por execução e produzem CSV e figuras. |

## Modo experimental e bancada WAN

- `portal/static/network.mjs::browserCachePolicy` consulta capacidade e seleciona a política de Fetch. `observedLoader` confere a confirmação do Edge por resposta.
- `edges/nginx.conf.template` aplica a política downstream e normaliza as duas diretivas automáticas somente no perfil declarado.
- `scripts/wan/experiment.py` executa a matriz serial com saldo cumulativo e mantém os Edges isolados. `tcp_observer.py` conserva metadados de conexão. `analyze.py` cruza os IDs e `plot.py` renderiza as tabelas offline. [Decisões e resultados](wan-validation.md)


## 05.1 - CLI de NetEm

`scripts/netem/profile.py` delimita campos, unidades, direções e peers. `Lab.identity` valida container, namespace, rede, MAC, IP e índice antes de `Lab.apply` instalar PRIO, classe NetEm e filtros. `Lab.verify` lê o estado efetivo do kernel. `Lab.reset` cruza o journal com o estado atual e remove a disciplina do próprio laboratório. `scripts/netem/measure.py` implementa as cargas TCP/UDP usadas junto às sondas ICMP do iputils. [Explicação, limites e recuperação](network-emulation.md)


## 05.2 - Contrato, agenda e atribuição

`portal/lab/netem_profile.py` valida o perfil v1 usado pela CLI 05.1 e pelo cenário v2 do Runner. `NetworkRound` em `scripts/experiment_network.py` serializa as mudanças e registra os marcos do kernel. `Lab.attach` reaproveita os namespaces verificados do workspace. `attribution()` diferencia a identidade do trace, o perfil solicitado, o tratamento verificado e a cobertura efetiva da demanda. O portal correlaciona a série de QoE do HLS.js ao marco de liberação da rodada. [Método e funções](network-integration.md)


## Scripts da campanha de rede

`scripts/network_campaign/corpus.py` gera o HLS sintético e o manifesto criptográfico. `run.py` congela a matriz e supervisiona a CLI do Runner. `player.cjs` captura o Chrome e `browser.py` cruza IDs, caminhos, status e tamanhos. `analyze.py` preserva uma linha principal por run e gera figuras a partir de tabelas. Em `scripts/netem/lab.py`, `Lab.change_rate` registra a troca no journal, mantém a raiz e confirma a fila no kernel. [Procedimento e limites](network-campaign.md)

## Perfil operacional WAN

`scripts/platform.sh` supervisiona `scripts/experiment.py serve --recover`. `Docker.verify` verifica a topologia antes do tráfego. No uso normal, `compose.wan-normal.yml` restaura o HTTPS Nginx direto ao Origin. Uma rodada usa `Docker.switch_wan` para remover a rede externa dos Edges e encaminhar a demanda a `scripts/wan_gateway.py`. O gateway conserva o orçamento experimental. O catálogo, o corpus, o aquecimento e os HITs são diferenciados nos registros. [Percurso de uma requisição e funções](wan-integration.md)


### Operação rápida de clientes pela VPS

`Quick.set_clients` registra mídia, destino, política e quantidade desejada e usa a API existente do gerador. Enquanto `Run.prepare` lê as playlists HLS, os ajustes de quantidade ficam pendentes. `Quick.tick` aplica a alteração assim que o gerador fica pronto. O journal separa a propriedade do run da admissão WAN para permitir cancelamento e recuperação.

O Nginx identifica o gerador pelo IP interno verificado. HIT usa o cache compartilhado do Edge. O upstream de MISS do gerador usa o gateway local com orçamento e autenticação por topologia. O player continua no caminho HTTPS direto. O NetEm classifica as duas entregas pela interface de saída do Edge, usando os destinos dos consumidores. [Operação e cotas](wan-integration.md#clientes-rápidos-durante-a-reprodução)

## MiniCDN 2.0 - base visual

`portal/static/portal.css` define os tokens em `:root` para o portal e a prévia da Arquitetura. As folhas dos controles rápidos e da Arquitetura reaproveitam as variáveis de foco, campos, superfícies e tipografia. Em `portal/index.html`, o cabeçalho usa os hashes existentes. Em `portal/static/portal.mjs`, `navigate()` associa o estado de navegação às áreas. `renderCatalogStatus()` traduz carregamento, erro e resultado da consulta em rótulos anunciáveis e cores. [Fluxo e matriz](interface.md)

## MiniCDN 2.0 - biblioteca

`mountCatalog()` em `portal/static/catalog.mjs` projeta os itens validados por `getCatalog()`. `filterPublications()` e `catalogDuration()` cuidam de busca por título e apresentação de duração, inclusive para itens legados. As capas são desenhadas por `catalog.css`. Em `portal.mjs`, `openPublication()` repassa a seleção ao controle real `#asset` e abre `#reproducao`. `startFromControls()` mantém a abertura do player para clientes que acionam o botão de início via DOM. A admissão de sessão, seleção de rota e as requisições de mídia continuam sob `start()` e `startPlayer()`. [Relatório e matriz](interface.md)

## MiniCDN 2.0 - superfície do player

`mountPlayer()` recebe a única instância de `#video` e devolve `updateForm()` e `leave()` para a integração visual. O módulo cria um temporizador de inatividade cancelável, calcula tempo e intervalos de buffer, respeita os bloqueios da W2 e alterna os painéis existentes. O módulo delega busca, volume, pausa e retomada ao próprio elemento de mídia. `start()`, `startPlayer()`, `finish()`, `teardown()` e `failover()` permanecem em `portal.mjs`. Os callbacks de quadro, eventos de ABR e comunicação com o Controller preservam as responsabilidades originais. [Detalhes da Etapa 3](interface.md#fluxo-e-defesa)

## Etapa 3.1 - camadas do player

Em `player.css`, a altura do palco vem da janela no contexto dedicado e nunca das dimensões dos painéis. `navigate()` aplica `data-cinema` para o fragmento `#reproducao`. A presença do painel Avançado mantém o contexto global. `showPane()` e `closePane()`, em `player.mjs`, comandam os nós permanentes. Quando o foco volta ao controle que abriu um painel, `reveal()` reapresenta a barra e conserva o temporizador de inatividade existente. [Medições e montagem](interface.md#geometria-e-revisão-visual)

## Etapas 4 e 5 - janelas e projeções de estado

`mountFloatingPanels()` ajusta cada janela por captura de ponteiro ou setas e limita o retângulo ao espaço do `#player-dock`. `mountPlayer()` altera a visibilidade dos três modos de estatísticas. `render()` mantém a atualização dos valores e usa `row.kind` e `row.transport` para combinar filtros do histórico. `syncQuick()` encaminha a condição confirmada ao componente. `quickCommand()` continua responsável por executar e aguardar os recibos. [Matriz suplementar](interface.md#matriz-suplementar-da-etapa-4)

## Etapa 5.1 - Escala da superfície de streaming

`catalog.css` dimensiona a vitrine pela janela e a biblioteca pela margem fluida. `mountAppNavigation()` opera os nós existentes do cabeçalho e usa a mesma quebra de largura que a folha de estilos. `player.css` posiciona a configuração e as ferramentas dentro do palco. Essa separação permite aferir o tamanho real por `getBoundingClientRect()`, e o piloto de tela compara os retângulos em vez de inferir escala pela resolução. [Dimensões e decisões](interface.md#diagnóstico-visual-e-correções)

## Etapa 6.1 - Projeção do Laboratório

`showTechnicalArea()` apresenta os elementos originais na área principal. `openQuick()` reaproveita os mesmos elementos na gaveta do player. `renderGuide()` distribui os controles reais em grupos semânticos e preserva os callbacks e o estado do roteiro. `liveGuide()` usa `state` e `platform.active` para atualizar a vista existente. `lab.css` aplica o layout de três regiões apenas no contexto dedicado. [Auditoria e arquivos](interface.md#etapa-61---laboratório-experimental)

## Etapa 6.2 - Apresentação de Clientes

createClientsView() recebe o nó único #clientes. renderClients() fornece draft, platform e state produzidos por lab.mjs. A vista monta valores com textContent, agrega routes e preserva a edição de quantidade no grupo selecionado. Uma mudança de rota reutiliza os mesmos elementos.

scripts/experiment.py publica disponibilidade e snapshots de demanda por meio de portal/lab/api.py. generator/loadgen/engine.py calcula a meta, os estados, routes e delivery. generator/loadgen/http.py extrai a identificação do Edge da resposta. Os botões de Clientes chamam act() e independent() para usar os comandos e recibos existentes. As validações do Runner e do gerador continuam aplicadas. [Contrato e arquivos](interface.md#diagnóstico-e-dados-disponíveis)

## Consolidação da Etapa 6

infrastructure.mjs atualiza badges e inspeções com a resposta de /api/edges e usa renderInfraRunner() para aproveitar o snapshot que lab.mjs já recebeu. O acionamento de um Edge abre a seção de inspeção e posiciona o foco. O polling de portal.mjs continua no mesmo intervalo e com a mesma guarda. lab.mjs continua selecionando execuções, aplicando os predicados de comparação e lendo os arquivos. O agrupamento dos controles e das métricas não altera o conteúdo retornado pelo Runner. [Matriz](interface.md#complemento-à-matriz-funcional)

## Avançado, Preparar aula e prévia estática

openQuick() reutiliza os elementos de Laboratório e Clientes e só altera seu contexto de apresentação. A revisão e o envio, preparação, revalidação e recibos mantêm os contratos existentes. renderPreparationContext() consulta apenas o estado local que refreshLab() já atualiza. architecture.js renderiza os capítulos a partir de architecture-data.js. O mesmo renderer monta a aba e a prévia, e exportSvg() serializa a visualização corrente. [Matriz final](interface.md#matriz-suplementar-de-encerramento)

## MiniCDN 2.0 · Capas opcionais

`media-manager/app/covers.py` normaliza a imagem com FFmpeg e obtém a revisão
pública do JPEG. `receive_upload()` aceita a parte opcional `cover` no
multipart. `Jobs.stage_cover()` guarda a imagem durante o processamento e
`Jobs.change_cover()` escreve uma substituição atômica junto da versão publicada.
Assim o catálogo usa o mesmo identificador do HLS, sem migração no SQLite.

`public_representation()` inclui `thumbnail_path` quando há imagem. A rota
do Nginx a serve separadamente do HLS. No portal, `publicationCover()` valida
o caminho da capa na mesma versão do manifesto, e `paintPublicationArt()`
mantém a arte padrão enquanto não houver um JPEG carregado. A política
`img-src` aceita o Origin configurado no catálogo.
