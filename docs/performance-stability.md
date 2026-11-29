# 04.6.1 — Desempenho dos Edges e preparação dos benchmarks

Revisão local de 28/11/2026 no Debian WSL2, Docker Engine 29.9.3, Compose 5.7.1 e Nginx 1.30.8. A comparação fixa a revisão de produção anterior em `fd4bf46c3cadc4c3385d8676046a9339f35384c3` e os registros acadêmicos em `b99760f810a29bb5e39a76e5b873633eba83c09a`. X01–X03 e D01–D04 preservam os resultados registrados. Os artefatos da 04.6.1 ficam no repositório acadêmico.

## O custo de um MISS

Em sessões exploratórias, o operador observou medianas de 645,2 ms no Origin direto pela rede, 22,7 ms em HIT e 1.329,2 ms em MISS. Sem trace pareado, isolamento do cache do navegador e logs upstream por requisição, esses valores ajudam a formular hipóteses. As condições dessas sessões são diferentes das condições locais abaixo.

`tests/run-phase04-6-1-edge.sh` monta o template e o entrypoint do commit anterior em dois Edges (os arquivos têm o mesmo Git blob na revisão acadêmica) e os arquivos atuais em dois Edges equivalentes. Todos usam o mesmo binário, Origin sintético, limites por contêiner e rede Docker interna sem portas publicadas. A sonda usa HTTP/1.1 de forma explícita. O caminho direto usa HTTPS. O acesso aos Edges usa HTTP, e o upstream dos Edges usa HTTPS com CA e SAN locais. Cada condição solicita sequencialmente os mesmos dez segmentos de mídia fixa e 480p, somando 2.839.928 bytes por condição. Corpo, caminho e SHA-256 são conferidos. Em cada Edge com cache, a primeira passagem parte de volume novo e a segunda ocorre antes de vencer a validade de cinco segundos do fixture.

| Caminho | Tempo total até o fim do corpo, mediana (ms) | Medianas Nginx connect / header / upstream / request (ms) | GETs / conexões / handshakes TLS completos no Origin |
|---|---:|---:|---:|
| A · Origin direto | 2,73 | — | 10 / 1 / 1 |
| B · Proxy sem cache, anterior | 11,91 | 3,5 / 6 / 9,5 / 9 | 10 / 10 / 10 |
| B · Proxy sem cache, atual | 4,17 | 0 / 1 / 4 / 3,5 | 10 / 1 / 1 |
| C · MISS, anterior | 8,86 | 4 / 5 / 8 / 8 | 10 / 10 / 10 |
| C · MISS, atual | 5,73 | 0 / 1 / 5,5 / 5 | 10 / 1 / 1 |
| D · HIT, anterior | 0,91 | — / — / — / 0 | 0 / 0 / 0 |
| D · HIT, atual | 1,06 | — / — / — / 0 | 0 / 0 / 0 |

O total é medido no cliente desde o envio do GET até o fim do corpo. Os tempos do Nginx têm granularidade de um milissegundo. As medianas são independentes e arredondadas. Um 0 no tempo de conexão é consistente com reutilização e, sozinho, é insuficiente para prová-la. A prova é a repetição de `$connection` e o incremento de `$connection_requests` no Origin, ligados ao ID emitido pelo Edge. Nenhuma conexão do ensaio principal registrou handshake retomado. Um handshake TLS retomado estabelece uma nova conexão e é contado separadamente. Dez amostras sequenciais demonstram o mecanismo local. A ordem de execução foi fixa e a comparação tem escala de milissegundos em uma única máquina.

### Configuração anterior e atual

| Aspecto | Anterior | Atual |
|---|---|---|
| URL de upstream | `proxy_pass $edge_origin$uri`, com resolução da URL variável | Grupo `edge_origin_backend`, com protocolo, autoridade e porta extraídos de `EDGE_UPSTREAM` no entrypoint |
| DNS | Resolver Docker com validade de 30 s | Mesmo resolver e validade no grupo com `zone` e `server ... resolve` |
| Conexões ociosas | Dez conexões TCP/TLS para dez GETs em B e C | `keepalive 8 local` por worker e até 15 s ociosos. O número oito dimensiona somente a reserva ociosa |
| SNI, Host e TLS | SNI habilitado, certificado verificado, contexto dependente do upstream variável | SNI e verificação explícitos pelo hostname original. `Host` mantém a autoridade original e a porta quando informada. `proxy_ssl_verify on` e `proxy_ssl_session_reuse on` |
| Cache e HTTP | Chave por Origin e URI, validação estrita de caminhos, cache lock, revalidação, Range e regras de buffering | Mesmas diretivas. O caminho canônico validado é enviado ao grupo sem sufixo em `proxy_pass` |

A ausência de reaproveitamento no caminho variável foi medida mesmo com HTTP/1.1 e `Connection` vazio. O pool usa um grupo com resolução dinâmica para preservar mudanças de endereço. Fixar IP simplificaria o ensaio, porém congelaria a configuração de destino. A checagem de autoridade também valida portas de 1 a 65535. As sondas diagnósticas permanecem em caminho separado. Em um ensaio dirigido, o mesmo Origin mudou de endereço na rede interna. Após 32 s, o mesmo segmento chegou pelo novo endereço, com SHA-256 idêntico e sem reload do Edge.

O ensaio confirmou Range 206 com os 188 bytes esperados e BYPASS intencional, rejeição de query, resposta ao cliente 200 com revalidação 304 no upstream e quatro GETs simultâneos no mesmo objeto com uma consulta ao Origin. SNI e Host foram observados no Origin. O cliente direto rejeitou a CA quando ela ficou fora de seu conjunto de confiança. O Edge manteve verificação com a CA do laboratório, usada apenas no teste.

### Hipóteses que exigem medição adicional

- A resolução de DNS e o handshake podem compor a latência de um MISS remoto com RTT maior. O relógio do Nginx não isola o tempo de DNS nem as etapas do handshake no caminho original. O valor de aproximadamente 684 ms de diferença entre as medianas exploratórias precisa de um ensaio pareado e logs remotos autorizados.
- O proxy mantém seu buffering e a gravação do cache. Os tempos de cliente e upstream incluem etapas sobrepostas. Uma subtração entre eles não identifica escrita em disco puramente. O `docker stats` do ensaio registra uma fotografia dos recursos antes da sonda. Pressão de I/O, saturação de CPU e espera de cache lock sob uma carga representativa continuam sem medida neste ensaio.
- O acesso remoto direto pode negociar outro protocolo com o navegador. O ensaio comparou HTTP/1.1 em cada caminho, sob o mesmo corpus local. Sem logs ou captura formal do protocolo remoto, multiplexação, RTT e variabilidade dos enlaces seguem como hipóteses.
- As conexões ociosas são por worker. A etapa científica deve registrar workers, cotas, tempo ocioso, ordem das condições e o estado inicial do pool. Expiração do cache de mídia e reconexão TCP são estados independentes.

[Upstream Nginx e keepalive](https://nginx.org/en/docs/http/ngx_http_upstream_module.html) · [Proxy Nginx e TLS](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

## Cache do navegador e métricas

Em modo experimental, `portal/static/network.mjs::observedLoader` usa `fetch(cache: "reload")` no Origin direto. Para Edges, o navegador permanece no modo Fetch padrão. A resposta experimental do Edge envia `Cache-Control: no-store` ao navegador após a decisão do cache interno. Enviar `Cache-Control` ou `Pragma` do cliente aos Edges acionaria BYPASS pela configuração atual. Em uma preparação futura com navegador que já usou o modo normal, comece com perfil descartável ou limpe o cache do navegador antes da primeira sessão experimental. Assim, respostas armazenadas antes da mudança de política ficam fora do ensaio. Uma sessão nova no portal, por si só, preserva o cache HTTP do navegador.

`deliveryTotals` conta requests e bytes por transporte. A fração de HIT usa, no denominador, respostas HTTP 200 confirmadas pela rede, sem erro e marcadas HIT, MISS, EXPIRED, REVALIDATED, STALE ou UPDATING. A fração por bytes usa o corpo das mesmas respostas. BYPASS, DISABLED, falhas, cache local e ausência de confirmação ficam fora das duas frações. `deliveryType=cache` identifica cache do navegador quando disponível. `transferSize=0` sozinho é inconclusivo. Sem confirmação, os cabeçalhos visíveis ficam no histórico e a amostra não alimenta os HITs de rede. TAO permite os dados detalhados de Resource Timing, e CORS permite usar a resposta e ler os cabeçalhos explicitamente expostos.

No Chrome, quatro sessões em uma mesma aba solicitaram VOD em 360p, duas no Origin e duas no Edge 02. O Origin entregou sete objetos por sessão pela rede, com IDs distintos entre repetições. O Edge retornou sete MISS na primeira sessão e sete HIT na segunda com IDs novos e sem BYPASS. O portal confirmou 3 MISS e 4 HIT pela rede nas respectivas sessões. Quatro e três amostras do Edge ficaram sem confirmação pelo Resource Timing. As frações acumuladas foram 0% na primeira e 100% na segunda, por requisições e por bytes elegíveis. Esses denominadores são menores do que os sete objetos observados pelo CDP. O ensaio começou com perfil novo e preservou o perfil entre sessões.

Para futuros ensaios remotos, use perfil dedicado, mantenha `no-store` na saída dos Edges experimentais e verifique novamente TAO, CORS, `X-Cache-Status` e IDs. A exposição do `X-Request-ID` no Origin remoto continuará condicionada a autorização específica. A validação futura deve reconciliar o cabeçalho com logs reais antes de calcular offload.

## Failover em reprodução real

Na 04.6, a janela de 52 s terminou sem comprovação de retomada. O baseline acionava a reatribuição após erro fatal de rede do HLS.js. A biblioteca permite vários retries antes desse evento e o loader da aplicação pode aguardar até 15 s por tentativa. A captura antiga é insuficiente para atribuir sua falha a uma causa única. Na 04.6.1, as rotas automáticas no laboratório têm até uma retentativa por política de manifesto, playlist e fragmento. A seleção manual conserva as políticas anteriores. O player interrompe o carregamento antigo quando detecta a falha fatal. O Controller confirma a inelegibilidade antes de reatribuir, preserva o ID da sessão e permite uma única troca. O heartbeat continua no intervalo configurado de 5 s, e a sessão expira após 20 s sem atualização. A reatribuição observada foi aceita na primeira tentativa, evidenciando saúde suficiente no Edge alternativo e sessão válida naquele momento.

O ensaio reteve um GET futuro com CDP, parou o Edge 01 do laboratório e informou falha de conexão ao pedido retido. O retry seguinte percorreu o caminho real até o Edge parado. Sem instrumentos para separar falhas idênticas de rede e CORS no Fetch, o diário usa a categoria conjunta do loader. As sondas confirmaram a indisponibilidade. Na rodada de confirmação:

| Marco | Resultado |
|---|---:|
| Posição antes da parada | 0,536 s |
| Última posição no Edge 01 e posição pedida na troca | 5,934 s |
| Posição no evento de retomada no Edge 02 | 5,934 s |
| Posição com progresso e player pronto no Edge 02 | 6,169 s |
| Da falha fatal ao evento de reprodução | 174 ms |
| Da confirmação da parada ao evento de reprodução (relógio UTC) | aproximadamente 3,40 s |
| Da injeção da falha ao progresso verificado | 3,58 s |
| Rebuffering confirmado antes da troca | 1 interrupção, 3,26 s |

O diário contém manifesto e três segmentos 200 vindos do Edge 02, a nova decisão e a mesma sessão. A demora até erro fatal inclui o retry. A medida de 174 ms começa somente nesse erro e inclui reatribuição e partida do novo player. O diário encerra o stall já confirmado ao suspender o player na reatribuição, por isso as janelas de stall e recuperação devem ser relatadas separadamente. O caso demonstra retomada dirigida com interrupção em VOD fixo. D05 segue experimental para migração proativa e para outros perfis de falha, incluindo timeout sem recusa rápida, circuitos intermitentes e troca ABR. Nenhuma condição de indisponibilidade foi reproduzida na VPS.

[Política de carga do HLS.js 1.7.4](https://github.com/video-dev/hls.js/blob/v1.7.4/src/config.ts)

## Runner e comparabilidade científica

A auditoria reprocessou os quatro pilotos da 04.6 a partir dos CSV/JSONL e traces versionados, usando a janela efetiva para métricas agregadas. Os quatro compartilharam a mesma chave de demanda. No A, B e C foram 13 requisições de demanda no Origin. No D, o Origin recebeu 13 de aquecimento e zero durante a demanda. Atribuição por IDs e path/bytes reproduziu os resumos. Os 100% de offload em D correspondem ao piloto, em relação a A e com warm-up excluído. O custo total de pré-aquecer o corpus permanece visível separadamente.

A condição B convertia todos os grupos para Edge 01 e os pilotos C/D distribuíam grupos. Essa divergência variava o número de servidores juntamente com o cache. Agora, `portal/lab/contract.py::scenario` preserva os Edges definidos nos grupos fixos B/C/D. A continua dirigindo tudo ao Origin. `placement_key` identifica a distribuição planejada dos grupos e `portal/static/lab.mjs` exige chaves iguais para comparar duas condições de Edge. `comparison_key` mantém a identidade do trace, corpus e limites para o offload frente a A. A interface exige metadados de posicionamento nas comparações Edge–Edge, inclusive ao consultar registros anteriores. A atribuição atual de antigos pilotos pode ser recalculada offline, sem regravar os originais.

- Percentis históricos são calculados pelo método de posto mais próximo e usam tentativas 200 concluídas para latências/vazões. RPS divide as tentativas da demanda pela janela efetiva. A fração de erro divide as falhas sem cancelamento pelas tentativas, com cancelamentos reportados à parte. O throughput agregado usa bytes entregues com sucesso na janela, incluindo a pressão de uma execução ritmada. A telemetria distingue taxa do corpo e taxa total. Trate a execução como unidade experimental da 04.7.
- Offload exige baseline A completo, chave de demanda em comum, logs reconciliados e denominador positivo. A condição sem cache informa hit ratio indisponível. Um MISS por si só é insuficiente para contar consultas ao Origin.
Um piloto dirigido de **B**, com duas rodadas, usou 6 GETs no Edge 01 e 7 no Edge 02 em cada rodada. A chave da distribuição coincidiu com C/D do plano histórico e as duas rodadas preservaram a mesma chave de demanda. O exercício confirmou 13 respostas upstream reconciliadas por rodada, cache desabilitado nos dois nós e restauração da zona de uso normal. O Runner rejeitou B com destino Origin, quatro repetições em um run e grupo automático em modo científico. As 18 amostras de contêiner registraram picos de 45,70% e 29,62% das cotas dos Edges e 3,59% da cota do gerador. O event loop do gerador registrou máximos de 20,62 e 18,55 ms nas rodadas. Essas fotografias descrevem o piloto e não definem capacidade máxima.

- O coletor local amostra contêineres verificados via `docker stats`. A meta é 2 s, com UTC e atraso observado. A cota de CPU divide o percentual de um núcleo na normalização e a memória é registrada em bytes. O motor registra próprio CPU acumulado, RSS e atraso do event loop. Os pilotos históricos tiveram picos de atraso de 1,64 a 4,02 ms. Valide atraso, throttling, janela e granularidade de amostragem no piloto de capacidade da 04.7.
- Os limites de execução, a trava de campanha, o cancelamento e o armazenamento de parciais permanecem no Runner validado na 04.6. A preparação, o warm-up e a demanda têm eventos separados. Retentativas e cancelamentos aparecem nos logs e inviabilizam a atribuição científica quando impedem reconciliar a demanda completa.
- O contrato atual permite no máximo três repetições por run, com exportação `r1`–`r3`. Para fazer cinco futuramente, rode cinco runs independentes de uma rodada em ordem contrabalanceada, identificados externamente por bloco e repetição. Se for preciso agrupamento nativo, estenda schema, URLs/exportação, orçamento e validações em conjunto.
- Grupos automáticos permanecem exploratórios. O estudo de políticas exige um bloco separado da matriz fixa A/B/C/D, com demanda congelada, política registrada como tratamento, estado inicial controlado, distribuição efetiva e capacidade comparável. A revisão também recomenda registrar a revisão e a configuração efetiva dos Edges no manifesto de cada bloco antes da campanha. A chave atual identifica a demanda, e a equivalência de hardware/revisão deve ser verificada pelo operador.

## Reprodução

Use somente um corpus sintético VOD. Os ensaios requerem rede de laboratório ociosa e os artefatos têm nome novo. O procedimento para gerar o corpus, preparar o workspace e construir as imagens está no [manual do laboratório](experiment-lab.md).

~~~sh
timeout -k 20s 245s bash tests/run-phase04-6-1-edge.sh "$FIXTURE/public" "$OUT/edge"
python3 tests/edge_performance_summary.py "$OUT/edge"
timeout -k 20s 200s bash tests/run-phase04-6-1-edge.sh "$FIXTURE/public" "$OUT/edge-dns" dns
PYTHONPATH="$PWD/scripts:$PWD/portal:$PWD/generator" python3 tests/experiment-archived-audit.py \
  evidence/phase04/20261128-experiment-local/pilots
EXPERIMENT_VERIFY_CACHE=1 timeout -k 50s 465s bash tests/run-experiment-failover.sh "$LAB" "$OUT/browser"
~~~

A última linha usa o Chrome indicado por `EXPERIMENT_CHROME`, o Node indicado por `EXPERIMENT_NODE` e, no WSL com Chrome do Windows, `EXPERIMENT_BROWSER_TMP` em uma pasta temporária acessível dos dois sistemas. Use um workspace de ensaio novo para começar com o cache de mídia frio. Prepare a imagem do portal com a revisão em teste. O ensaio de falha para exclusivamente o Edge 01 do laboratório. Os wrappers coletam artefatos em arquivos, encerram contêineres e Chrome em sucesso ou falha e registram inventário. Os volumes/cache e logs de teste ficam preservados para auditoria.

## Perguntas para a defesa

**Por que a otimização melhora MISS e preserva HIT?** MISS atravessa o Origin e pode aproveitar uma conexão TCP/TLS existente. HIT é servido a partir do cache local e as amostras HIT tiveram zero GET ao Origin.

**Por que um HIT pode aparecer com uma amostra inconclusiva?** O cabeçalho descreve a resposta original. A atribuição depende de evidência de que a resposta atravessou a rede naquela sessão.

**Por que um trace igual ainda não basta para comparar cache?** Se os mesmos objetos e horários forem distribuídos por números diferentes de Edges, variam também a cota agregada e o trabalho por servidor. A comparação de cache controla ambos.

## Continuidade na 04.7-WAN

O ensaio histórico acima preserva a configuração e os resultados da 04.6.1. O seletor posterior usa uma política por sessão inclusive no modo de uso normal do portal. A medição remota moderada levou a comparação do pool HTTPS até o Origin vigente, em volumes locais de teste. [Resultados WAN e nova política](wan-validation.md)
