# Campanha experimental local da Mini-CDN — 04.7

A campanha estima efeitos observáveis de cache HTTP sobre entrega HLS, uso do Origin e reprodução real. A apreciação da qualidade do vídeo por pessoas exigiria um estudo próprio. O desenho e seus limites foram estabelecidos no [protocolo](benchmark-protocol.md).

## Ambiente, corpus e método

O bloco ocorreu em Debian WSL2, em um único host com quatro CPUs lógicas disponíveis ao Docker e cerca de 4,8 GiB de RAM. Os dois Edges compartilham CPU, disco e rede física do host. Os dados passam pela bridge interna, com HTTP/1.1 para a demanda. As sondas percorrem o caminho de ingresso e o upstream local. O nó de controle atribui sessões, e o HLS passa direto pelo servidor selecionado. A configuração Nginx conserva keepalive, resolução dinâmica e verificação TLS quando configurado HTTPS. O estado de conexões foi controlado pela troca de workers após o warm-up. O Chrome usou um perfil novo por sessão.

A codificação sintética precedeu toda a campanha. Os três VODs fixos têm 12 s, 1280 × 720, H.264/AAC, 24 quadros/s e duas partes de 6 s. As taxas médias observadas foram aproximadamente 0,159, 2,794 e 2,773 Mb/s. A mídia intermediária é também a fonte para as variantes 360p, 480p e 720p no teste ABR. `media-manifest.json` preserva raster, codecs, bitrate, extensão de cada segmento e SHA-256 de playlists e objetos.

A referência de 180 s foi reduzida para que o estudo preservasse repetições, três sinais e a paridade de demanda com custeio local. O piloto, fora da análise principal, terminou em 18,38–48,32 s por run, contando preparo e encerramento. As tentativas iniciais de partida e esquema foram arquivadas. A janela de demanda é mais curta do que a duração da mídia simulada. Registre o prefetch ao interpretar vazão agregada ou desempenho com 1, 5 ou 10 clientes.

A análise usa a execução como unidade de repetição. Condições do mesmo bloco reaproveitam versão, objetos, agenda e limites. Requisições agrupadas servem para descrever distribuição e cauda. Os objetos de preparação, warm-up e demanda carregam IDs para reconstruir a atribuição. A preparação do corpus, a revisão base, o hash do protocolo e as fontes efetivas ficam no arquivo de evidências acadêmico.

## Resultados de cache e entrega HTTP

O protocolo congelado teve 60 posições A/B/C/D, cinco para cada par condição × quantidade de clientes. Foram necessárias 61 tentativas. A primeira D com cinco clientes excedeu o timeout de aquecimento, sem iniciar a demanda. A única repetição preservou o cenário e completou a posição, com run `e9d0fec48d694ec088c5d64a`. As 60 medições válidas completaram 960 objetos planejados com integridade SHA-256, chaves de demanda iguais por bloco e distribuição B/C/D igual. C contou um MISS por par Edge/objeto. D teve todos os GETs de demanda em HIT. A e B entregaram os objetos sem estado de cache elegível. Os 1.410 GETs planejados do conjunto HTTP incluem ainda os 450 do bloco R.

| Caminho · 10 clientes | Mediana dos runs (ms) | TTFB mediano dos runs (ms) | p95 / p99 agrupados (ms) | Vazão agregada mediana (Mb/s) | Mediana de GETs de demanda no Origin |
|---|---:|---:|---:|---:|---:|
| A · direto | 3,29 | 1,21 | 32,00 / 45,06 | 167,21 | 30 |
| B · sem cache | 4,19 | 1,67 | 35,46 / 144,81 | 167,22 | 30 |
| C · frio | 11,22 | 3,44 | 80,32 / 505,77 | 156,68 | 18 |
| D · quente | 12,95 | 2,29 | 103,10 / 176,13 | 159,74 | 0 |

A tabela usa cinco runs e 150 respostas bem-sucedidas por linha. A mediana resume as medianas por run. As caudas agrupam 150 observações para descrição. Os contrastes pareados usam cinco diferenças entre runs. De A para B a diferença mediana de tempo total foi +0,90 ms. O intervalo bootstrap exploratório para a diferença média foi de +0,67 a +4,52 ms. De C para D a diferença mediana foi +6,16 ms, com intervalo de −3,08 a +13,83 ms para a diferença média. A mediana dos tempos por segmento, isolando playlists, foi 13,34, 13,56, 22,68 e 21,19 ms em A, B, C e D. A economia de Origin apareceu com clareza. Os tempos de entrega variaram e o caminho direto teve a menor mediana local com dez consumidores. Esse recorte não demonstra ganho universal de latência pelo cache.

Com dez clientes, C teve **40,00% de HIT por requisição e 34,02% por bytes** em mediana, com as mesmas frações de offload do Origin na demanda. D teve **100% de offload de demanda**, com 18 GETs e 17,18 MB (medianas decimais) de aquecimento no Origin. Ao incluir o aquecimento, D economizou **34,02% dos bytes** em mediana em relação a A. Para um e cinco clientes a distribuição da carga usada nesse corpus produziu ausência de reutilização dentro do mesmo Edge na janela fria. O custo do aquecimento de D igualou a referência de demanda em A nesses níveis. Por isso o offload durante a demanda e o custo total podem levar a leituras diferentes.

As sondas HTTP de pré-verificação tiveram medianas de 3,79 e 3,55 ms nos dois Edges nos runs do bloco HTTP. O gerador registrou máximo observado de 81,46 ms de atraso do event loop e RSS de 62,03 MiB. O coletor obteve 854 amostras por serviço, com 73 timestamps dentro das janelas de demanda. A memória máxima observada foi de 65,40 MiB no contêiner do gerador e 87,29/92,01 MiB nos Edges. O pico normalizado do gerador foi 42,76% de sua cota. Picos instantâneos da CLI chegaram a 205,52% da referência da cota no Edge 01 e a 115,38% no portal no escopo da rodada. A amostragem curta coincide com transições de ciclo de vida e é insuficiente para atribuir throttling ou saturação sustentada. A leitura de armazenamento pós-rodada, por montagem somente leitura, encontrou até 8.596.563 bytes nos arquivos de uma zona do Edge 01. O valor inclui metadados de cache.

## Roteamento automático

As cinco políticas completaram três repetições planejadas com hashes equivalentes por bloco, 60 decisões automáticas e 90 dirigidas. A tabela resume as sessões automáticas. Uma tentativa em um cliente **dirigido** expirou na rodada Random de ID `f4326da34bd947468b5645eb`. Os 30 GETs daquela rodada foram tentados, 29 tiveram sucesso e as dez decisões foram preservadas. A rodada continua nas estatísticas descritivas de roteamento com a falha sinalizada. As estatísticas de tempo usam respostas bem-sucedidas e a atribuição estrita de offload não recebe chave comparável nessa rodada.

| Política | Automáticas Edge 01 | Automáticas Edge 02 | Tempo mediano por run nos automáticos (ms) |
|---|---:|---:|---:|
| Random | 5 | 7 | 13,14 |
| Round Robin | 6 | 6 | 13,13 |
| Least Latency | 12 | 0 | 14,04 |
| Least Load | 0 | 12 | 12,62 |
| Adaptive | 4 | 8 | 14,33 |

Least Load encaminhou todas as novas reservas ao Edge inicialmente menos carregado. Least Latency selecionou o Edge 01 com as sondas disponíveis, mesmo sob a carga dirigida. Adaptive repartiu as sessões e teve a maior mediana de goodput de corpo por objeto entre as cinco políticas no recorte (1.184,52 Mb/s). Esse goodput de transferência em bridge local não representa capacidade residual, nem sustenta um ranking geral. Três repetições e variação do host limitam a comparação de desempenho.

## Reprodução real no Chrome

| Caminho | Sessões válidas | Startup mediano (ms) | Reprodução ativa mediana (s) | Stalls confirmados |
|---|---:|---:|---:|---:|
| A · direto | 3 | 1.452,2 | 11,89 | 0 |
| B · sem cache | 3 | 1.148,3 | 11,84 | 0 |
| C · frio | 3 | 715,2 | 11,88 | 0 |
| D · quente | 2 | 957,6 | 11,83 | 0 |
| Edge 02 · ABR funcional | 1 | 8.082,6 | 11,84 | 0 |

Foram 22 tentativas para 13 posições, com **12 sessões válidas**. A terceira posição D ficou sem exportação após a única repetição prevista. No conjunto corrigido, os seis objetos de D observados pelo Chrome foram HIT, com IDs reconciliáveis e sem BYPASS. Dois desses objetos ficaram sem confirmação pelo Resource Timing do portal. Em todas as sessões válidas, o CDP registrou 39 objetos correlacionados aos logs. O portal classificou 28 como rede confirmada e 11 como inconclusivos. Nenhum dos 39 foi identificado como cache do navegador na coleta CDP. O VOD fixo reproduziu 1280 × 720 a aproximadamente 2,794 Mb/s. A sessão ABR iniciou em qualidade automática, apresentou representação 480p ao final com raster de exibição 853 × 480 e registrou bitrate reproduzido de 1,636 Mb/s. Startup alto nessa única sessão descreve uma observação funcional. A ausência de stalls nesses VODs curtos e a amostra desigual de D não sustentam uma conclusão causal de QoE entre condições.

A primeira série preserva falhas de aquisição do Chrome e uma sessão D encerrada com MISS. O Origin anuncia `Vary: Origin`. Os GETs de preparo sem o cabeçalho da origem do portal aqueceram a variante errada para o Chrome. No reensaio de preparação, o GET e o HEAD usaram `Origin: http://127.0.0.1:8090`, com verificação HIT adicional depois da retirada dos workers anteriores. A automação passou a usar a navegação inicial da aba, evitando a segunda chamada CDP `Page.navigate`. Os prazos de aquisição mudaram, e os tempos de QoE continuaram medidos a partir da ação de reprodução. A revisão, os fontes originais, os resultados anteriores e suas substituições ficaram registrados. Nenhuma mudança no cache da aplicação foi necessária.

## Tabelas e figuras

As tabelas de artigo e as figuras SVG, PDF e PNG ficam no repositório acadêmico. Escolha os gráficos de latência, tráfego no Origin e startup para a apresentação. As séries temporais do ABR mostram buffer, bitrate efetivo e vazão observada no segmento. Os resultados parciais constam no índice junto aos válidos. [Dados brutos, tabelas e figuras](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase04/20261128-047-local)

## Interpretação e ameaças à validade

- **Interna.** A randomização dentro de blocos reduz viés de ordem. O cache de arquivos do sistema operacional, o compartilhamento de disco/CPU e o agendamento do WSL deixam efeitos residuais entre rodadas. Cada zona define estado do cache HTTP de mídia. O sistema operacional detém seu próprio cache de páginas. Um HIT no Edge e um HIT no cache de páginas têm implicações diferentes.
- **De construto.** Primeiro byte observado significa primeira leitura de bytes pela aplicação. Ele inclui esperas do cliente e do pool quando aplicáveis. Goodput mede o corpo, throughput total usa a janela de uma requisição, throughput agregado divide bytes bem-sucedidos pela janela do run, e bitrate de vídeo vem da representação. O tempo de sonda inclui HTTP e o próprio caminho medido.
- **De conclusão.** Cinco repetições por célula e três no Chrome/roteamento limitam precisão. Os percentis agrupados são descritivos. Um p99 com pouco mais de cem observações pode representar um único evento de cauda. Intervalos bootstrap usam pares de runs e são exploratórios.
- **Externa.** A escala de 1/5/10 clientes, um host, VOD curto e HTTP local impede extrapolar para Internet, TLS remoto, mobilidade, latência geográfica ou milhares de consumidores. O objeto de teste pode caber inteiramente na memória do host. A execução de experimentos sob NetEm pertence à Fase 05.
- **Instrumentação.** Amostras sem confirmação ficam fora das frações do navegador. A avaliação da saturação do gerador usa a RSS, CPU, atraso de loop e volume concluído no recorte. `docker stats` tem intervalo alvo de 2 s, e um run de demanda curta pode ter pouca cobertura direta. Picos que incluem o preparo são rotulados como máximos da rodada.

## Reprodução

Em Debian WSL2, a partir do clone com o código da 04.7, confirme Docker local, sub-redes dedicadas e nenhum endpoint em uso no laboratório. Mantenha serviços definitivos isolados. `EXPERIMENT_NODE` indica um Node disponível, `EXPERIMENT_CHROME` o binário Chrome e, quando o executável é do Windows, `EXPERIMENT_BROWSER_TMP` é um diretório temporário acessível pelo WSL e Windows. Use um workspace novo. Pare a geração de mídia antes de medir.

~~~sh
ROOT047=$(mktemp -d /tmp/minicdn-047.XXXXXXXX)
chmod 755 "$ROOT047"
PYTHONPATH="$PWD/media-manager" timeout -k 10s 230s python3 scripts/benchmarks/corpus.py "$ROOT047/fixture"
timeout -k 70s 11m bash scripts/benchmarks/run.sh pilot "$ROOT047"

export PYTHONPATH="$PWD/scripts:$PWD/portal:$PWD/generator"
python3 scripts/benchmarks/campaign.py freeze "$ROOT047/lab" "$ROOT047/main"
(cd "$ROOT047/main" && sha256sum -c protocol.sha256)
timeout -k 75s 57m bash scripts/benchmarks/run.sh main "$ROOT047"
timeout -k 75s 7m python3 scripts/benchmarks/retry_preparation.py \
  "$ROOT047/lab" "$ROOT047/main" "$ROOT047/preparation-retry"
timeout -k 75s 17m bash scripts/benchmarks/run.sh qoe "$ROOT047"
timeout -k 60s 8m bash scripts/benchmarks/regression.sh "$ROOT047/regression" "$ROOT047/fixture/public"

python3 scripts/benchmarks/collect.py "$ROOT047" "$ROOT047/evidence"
python3 scripts/benchmarks/analyze.py "$ROOT047/evidence" "$ROOT047/tables"
~~~

O wrapper inicia o Runner e espera a conclusão da etapa. Em interrupção, envie SIGTERM ao wrapper ou use Ctrl+C no terminal dono. O Runner cancela a demanda, fecha conexões e restaura a zona antes de parar. Preserve o workspace. `python3 scripts/experiment.py serve <workspace>/lab --recover --no-build` reconcilia um encerramento abrupto. A repetição de preparo interpreta somente timeout anterior à demanda, preserva o run anterior e registra seu ID. A coleta offline pode rodar novamente em diretório novo. Para gráficos, use `plots.py` com Matplotlib e passe os diretórios de tabelas e de saída, ou construa `scripts/benchmarks/Dockerfile.analysis` usando `scripts/benchmarks` como contexto e execute a imagem com `--network none`.

O ambiente original não tinha FastAPI no Python do WSL. Para o caso de short write da regressão, use a imagem do portal construída pelo piloto, com as árvores do Manager e de testes em modo somente leitura. Preserve o resultado inicial junto da repetição.

~~~sh
PROJ047=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["project"])' "$ROOT047/lab/workspace.json")
timeout -k 10s 70s docker run --rm --network none --read-only --cap-drop ALL \
  --pids-limit 24 --cpus .5 --memory 128m --tmpfs /tmp:rw,noexec,nosuid,size=32m \
  -v "$PWD/media-manager:/suite/media-manager:ro" -v "$PWD/tests:/suite/tests:ro" \
  -w /suite -e PYTHONPATH=/suite/media-manager:/suite/tests --entrypoint python "$PROJ047-portal" \
  -m unittest -v test_recovery.RecoveryTests.test_short_write_rejects_the_upload
~~~

Os logs por run ficam em `raw/*.json.gz` no repositório acadêmico. A pasta `qoe/` guarda sessões e logs de navegador separadamente. A análise reconstrói a atribuição e o resumo HTTP a partir dos registros. O diretório `tables/` oferece CSV de resultados, tentativas, sessões, recursos e comparações pareadas. Use os SVG/PDF para a versão do artigo e PNG para a apresentação. Os gráficos arquivados foram renderizados offline no host Windows com Python 3.13.5 e Matplotlib 3.11.0, sem instalar bibliotecas no WSL.

Para o ensaio original do Chrome, `qoe-revision.json` registra a revisão dos drivers e os casos repetidos. Se for preciso tratar somente a invalidade documentada, preserve o log original e use `BENCHMARK_QOE_REPAIR=1` com a etapa `qoe`. A rotina repete apenas falhas de coleta identificadas ou D com a variante incorreta e escreve em `qoe-repair/`.

## Perguntas para a defesa

**Por que A, B, C e D são necessários?** A mede a referência direta. B mantém o proxy e retira o cache. C mostra o processo de popularização do cache. D mede a entrega depois de preparar todo o conjunto solicitado.

**Por que um cenário quente pode eliminar tráfego de demanda e ainda consumir banda?** Cada objeto precisa chegar ao Edge. Separe a economia na janela de demanda do tráfego de aquecimento para analisar seu custo de preparação.

**Por que experimentar mais de uma política quando os Edges estão no mesmo computador?** A carga de sessões existente e os dados observados afetam o algoritmo mesmo que as diferenças de rede sejam pequenas. O desfecho de rota e o desempenho da entrega são medições distintas.

**Qual a diferença entre um cliente Python e o Chrome?** O primeiro gera uma agenda de GETs e mede transferência. O segundo decodifica e apresenta os quadros e mede quando o usuário começa a assistir ou sofre interrupções.

**Como evitar pseudorreplicação?** Use um valor ou contraste por run pareado. As transferências dentro do run compartilham portas, gerações de cache e recursos.

O [protocolo remoto proposto](benchmark-remote-protocol.md) descreve requisitos de autorização, proteção e limites para o próximo estudo WAN. O failover dirigido do D05 permanece documentado na [04.6.1](performance-stability.md#failover-em-reprodução-real).
