# Campanha local de condições de rede - Fase 05.3

Revisões de referência `0ca0dd63e43f1b4b7943f990dc6ef068591e35fc` e `bbcab75f9bf9dfc2efc6767f4d373e558e7e53b1`. A campanha usou Docker Desktop no Debian WSL2, Origin e Edges do laboratório e Chrome local. A análise mantém separados os pilotos 05.1 e 05.2, a referência local 04.7, o recorte WAN e as unidades experimentais da 05.3.

O tema 11 dos seminários da UFPA (pp. 4-5, versão 2026) fundamenta a comparação entre origem e múltiplos nós. As notas Redes Multimídia, cap. 3 (pp. 35-39 e 43-45), distinguem rede, buffer de reprodução e adaptação de taxa. As pp. 68-76 tratam de replicação e seleção de nós. A implementação usa cache sob demanda e escolhe sessões por API no laboratório. As métricas de startup e stall servem como indicadores objetivos de QoE deste player.

## 05.3a - Pré-validação

O Runner registra o fechamento das etapas NetEm no relógio monotônico. A instrumentação separa início da chamada, topologia e identidade, remoção da fila, instalação e leitura de confirmação. Para perfis adjacentes que mudam somente a taxa na mesma fila, `Lab.change_rate` valida a geração e os filtros, grava a transição no journal, executa `tc qdisc change` na fila filha e compara o estado lido com o perfil novo. A raiz PRIO e os filtros U32 são preservados. O reset continua validando a identidade e propriedade da raiz. Mudanças de enlace, sentido ou outros parâmetros usam a restauração e aplicação separadas. O horário de confirmação inclui operações do Docker e do kernel. Use o dado observado para determinar a tolerância operacional.

No portal, `delivery()` compara horário do Fetch com entradas de Resource Timing disponíveis quando o corpo termina. A entrada pode estar ausente nesse ponto. TAO restringe o que o navegador expõe em chamadas de origem diferente. Avaliamos o que apareceu ao fim da sessão, a URL e a política do cache. O cruzamento principal é CDP → cabeçalho X-Request-ID → log do Edge → log do Origin quando houver upstream. A URL canônica, o status e os bytes do corpo validam a junção. CDP guarda eventos de cache, término e falha. O dado do portal é preservado com sua classificação original. O relógio monotônico do Chrome descreve a sessão. O UTC liga o início da sessão ao marco de demanda do Runner. A diferença entre timestamps UTC não tem a garantia do relógio monotônico dentro de um processo.

No gerador, a admissão pelo semáforo e limitador de taxa precede o início da duração HTTP da sonda. O evento `controller-probe` registra as duas durações. Conexão, espera pelo pool e leitura diagnóstica ainda fazem parte do caminho HTTP observado. A decisão do Controller conserva algoritmos, pesos e janela. Os perfis de roteamento usam uma condição de atraso estático para um enlace de acesso. As chegadas congeladas são posteriores à janela de estabilização da sonda. O tratamento alterna os Edges por repetição. O replay guarda o mesmo trace dentro do bloco.

### Plano de tratamento

| Bloco | Pergunta e hipótese | Tratamento e controles | Desfechos |
|---|---|---|---|
| E01 | O cache fresco evita o atraso do trecho até o Origin? O atraso Cliente-Edge ainda afeta HIT? | A/B/C/D. Baseline e 25 ms extras por direção. Em A use Cliente-Origin. Em B/C/D use Edge 01-Origin. Contraste D no enlace Cliente-Edge 01. Dois consumidores fixos e mesmos segmentos 720p, trace, limites e preparação. | TTFB, tempo total, vazão útil, cache e bytes no Origin. |
| E02 | O jitter amplia a dispersão dos tempos HTTP com atraso base constante? | Cache quente, 40 ms por direção e 0 ou 10 ms de jitter. Usar distribuição normal quando o atraso é variável. | Variação HTTP por rodada, separada do desvio unidirecional da calibração 05.1. |
| E03 | O teto de entrega é compartilhado? | Cache quente, Cliente-Edge 01 no sentido Edge → cliente, 2 ou 5 Mb/s, um ou três consumidores. | Vazão útil individual e agregada, cronologia de downloads, filas. |
| E04 | A perda afeta recuperação TCP e tempos do conteúdo? | Cache quente, baseline e 1% nos dois sentidos do enlace de acesso. A duração, trace e requisições planejadas são os mesmos. | Drops, retransmissões de namespace, erros, TTFB e total. |
| E05 | Adaptar qualidade protege o buffer sob banda insuficiente para 720p? | 720p travado ou automático no mesmo corpus ABR, Edge 01 inicialmente frio, 2 Mb/s estáticos no sentido Edge → navegador e zero consumidores virtuais. O piloto mede 8 → 1 → 3 → 8 Mb/s. | Primeiro quadro, startup, séries de buffer e bitrate, qualidade, stalls, erros, tempo ativo e cronologia confirmada. |
| E06 | Políticas escolhem um caminho menos atrasado para novos consumidores? | Round Robin, Menor Latência e Adaptativa. Um grupo dirigido e quatro chegadas automáticas, estado quente equivalente e atraso estático alternado. | Destino, amostra, custo, candidatos e justificativa, erros e tempos. |

O esquema NetEm aceita taxas inteiras. No piloto temporal, usamos 1 Mb/s para o degrau baixo, com 360p abaixo desse teto nominal e 720p acima. O contraste principal usa 2 Mb/s estáticos para suprimir o erro temporal entre sessões. O corpus sintético de 168 s usa H.264, 12 fps e GOP de 24 quadros. As representações são geradas separadamente com quadros-chave alinhados em cada segmento VOD de 2 s. O manifesto registra bitrate real, pico, dimensões, tamanhos e SHA-256. A comparação do player usa o mesmo manifesto master e muda somente o seletor ABR. A geração ocorre antes de qualquer rodada definitiva. O corpus mediu 0,608, 1,325 e 3,291 Mb/s médios para 360p, 480p e 720p. Quinze primeiros pacotes de segmentos selecionados tinham marca de quadro-chave e PTS alinhado entre variantes.

Blocos aleatorizados com seed 530641. A unidade é uma execução independente. A ordem dos tratamentos dentro de uma repetição está no JSON congelado. A primeira mídia fornece objetos fixos para QoS. A comparação analítica usa medianas por rodada e diferenças dentro do bloco. Com poucas repetições, reporte dispersão e valores individuais. Não estime percentis de cauda a partir de poucas rodadas.

### Limites e critérios

Uma rodada ativa, até cinco clientes e conexões nos planos propostos, 32 requisições/s, zero retry e até 180 s de demanda. Teto por rodada de 32 MiB virtuais, 64 MiB de aquecimento, e 128 MiB no Chrome. Teto global de 90 runs, 120 min e 8 GiB em corpos HTTP contabilizados. A contabilização abrange demanda, upstream identificado e preparação. O orçamento de disco é acompanhado separadamente. Resguardar pelo menos 5 GiB livres e 480 MiB de RAM disponível. Interromper diante de falha de restauração, quebra de isolamento, tráfego inesperado, pressão de recursos ou duas rodadas inválidas consecutivas. Preservar cada run iniciado e seu motivo.

Dados estáticos exigem tratamento verificado durante a demanda, restauração, SHA-256, cache e trace reconciliados. A cobertura proposta é 90% das respostas de mídia CDP elegíveis, com amostras não classificadas em separado. A agenda temporal exige as transições reais dentro da tolerância congelada. Uma sessão limitada pela janela deve ser sinalizada e analisada com sua duração observada. O offload sob emulação exige pares de A e Edge com a mesma demanda, o mesmo tratamento nominal e logs reconciliados. Os conceitos de throughput do corpo, throughput total, bitrate de codificação e taxa configurada de enlace são distintos.

## Resultados da pré-validação

- No piloto estático C, a primeira instalação bidirecional levou 7,60 s. Foram 0,14 s para topologia, 2,35 s para identidade de interfaces e namespaces, 0,53 s para confirmar ausência de fila anterior, 1,79 s de instalação e 2,21 s de confirmação no kernel. O tempo residual inclui despachos e persistência. A remoção e confirmação do retorno ao baseline, com checagens de propriedade, levaram 4,72 s no total. O tratamento inicial estava confirmado antes da liberação da demanda.
- No piloto curto de taxas, as alterações em linha evitaram a retirada da raiz e dos filtros. Os custos administrativos das três trocas ficaram entre 3,40 e 4,86 s. As confirmações ocorreram com 3,44, 8,32 e 12,33 s de atraso, pois uma janela iniciada tarde deslocou a seguinte. A última janela foi truncada. A rodada ficou em estado de falha, com a rede e o cache restaurados.
- No piloto Chrome, as três trocas foram confirmadas em +33,46, +82,83 e +128,32 s, para pedidos em +27, +72 e +113 s. A meta de 2 s e a tolerância exploratória de 5 s ficaram excedidas. O estado do Runner confirmou execução e restauração. O contraste principal adota perfil estático. A sessão exploratória de ABR registrou 1,904 s de startup, 167,884 s de reprodução ativa, duas mudanças de qualidade e zero interrupções. O corpus, a cronologia e a reprodução são evidências funcionais desse recorte.
- A ação de iniciar no Chrome ocorreu 1,19 s após o marco UTC do Runner. A sessão CDP retornou 94 eventos de objetos. Entre 89 GETs de mídia completos e elegíveis, conciliamos 89 respostas pelo X-Request-ID, URL, status e tamanho. As 89 respostas foram MISS e tiveram Resource Timing disponível ao fim. O portal classificou 84 no momento em que a Promise do corpo terminou. A coleta tardia recuperou cinco transferências confirmadas pela rede nesse piloto. As demais entradas do CDP estavam fora do denominador descrito. TAO e CORS válidos permitiram a leitura dos tempos e IDs. O recorte explica um mecanismo de perda de cobertura, sem atribuir a ele todas as lacunas históricas da 05.2.
- Uma tentativa preliminar interrompeu o navegador porque a lista local do driver excluía a porta do catálogo do próprio laboratório. O driver passou a incluir a porta de loopback configurada. Houve também uma falha de pós-processamento por divergência entre o formato compacto da API e o formato de exportação da série do player. A reconciliação foi reprocessada sobre o bruto preservado, sem repetir a reprodução. O corpus de 168 s usou transcodificação sintética dedicada depois que a primeira tentativa extrapolou o tempo de codificação. Nenhuma transcodificação ocorreu nas rodadas quantitativas.

O desenho congelado planeja 70 rodadas. São cinco blocos pareados para cada uma das oito condições centrais de E01, dois contrastes dirigidos Cliente-Edge, três pares de 720p/ABR, dois blocos para cada condição E02-E04 e dois blocos E06 com o nó degradado alternado. O piloto mediu 55,56 s para a rodada estática de 16 s de demanda. A reserva para navegador, preparação e restauração motivou os blocos menores antes da campanha principal. A pré-validação de rede consumiu 1.073 s e foi deduzida dos 7.200 s permitidos. A geração offline do corpus fica em registro próprio. A entrada do navegador e a duração do bloco usam seus relógios registrados. A cobertura exigida antes da campanha foi 90%.

## Interrupção por expiração de auxiliares

A primeira passagem registrou 28 rodadas válidas. As sequências 29 e 30 falharam na checagem de identidade. O Docker registrou encerramento normal dos cinco auxiliares ao completar o `sleep 1800`. Ambas as rodadas inválidas foram preservadas e o supervisor parou conforme o limiar pré-registrado. O journal ficou ausente, os endpoints deixaram as duas redes e o processo terminou após 1.897,12 s.

O tempo de vida dos auxiliares do Runner passou para 7.500 s, acima da janela total de 7.200 s. A parada normal do supervisor continua a encerrar os auxiliares imediatamente. A CLI independente conserva a duração anterior. Os auxiliares não ganham novos privilégios. A retomada usa um projeto Docker novo para separar os logs, inclusive após o relógio civil do host voltar aproximadamente uma hora. As durações dos dois trechos vêm do mesmo tipo de relógio monotônico. O protocolo de continuação referencia o SHA-256 original. Seus 42 cenários correspondem linha por linha às sequências ainda sem uma tentativa válida, com ordem, seeds, controles, tratamento e corpus preservados. O saldo de tempo na retomada ficou em 4.229 s.

## Recuperação após reinício do Debian

Depois da primeira retomada, o Debian reiniciou e o conteúdo do workspace em `/tmp` desapareceu. O Docker recriou diretórios vazios para os mounts. Os volumes do gerador e os logs dos contêineres sobreviveram. A recuperação extraiu 30 execuções do gerador do projeto inicial, incluindo os dois pilotos com demanda virtual, e cinco do projeto de continuação. Os relatórios do gerador registram dez pedidos e dez respostas bem-sucedidas em cada uma das cinco execuções de continuação. Os 345 objetos conferiram com os logs dos servidores e com os SHA-256 do corpus regenerado. Isso comprova a demanda HTTP, mas não substitui os índices do supervisor, as confirmações NetEm, os relatórios finais das rodadas ou os registros do navegador. O motivo final do término da primeira retomada não pôde ser confirmado pelos registros preservados.

A passagem de recuperação utiliza um workspace persistente no Debian e um protocolo próprio. As condições mantêm o mesmo desenho. A quantidade de repetições foi reduzida antes de rodar essa matriz para respeitar o saldo autorizado. Os resultados extraídos do Docker e os novos runs completos ficam identificados separadamente. A reserva de tempo cobra 1.073 s da pré-validação, 1.897,12 s da primeira passagem e até 540 s da primeira retomada, uma estimativa conservadora diante da perda do orçamento monotônico daquela etapa. O saldo inicial para a passagem persistente foi de 3.689 s. A primeira inicialização dessa passagem esgotou o prazo de 14 s da prova de capacidade do Docker e terminou com zero dados de demanda. A saída e os 199,75 s dessa tentativa foram preservados. O prazo só para a prova isolada passou a 45 s. O protocolo foi congelado de novo com os mesmos cenários e saldo de 3.489 s. Foram congeladas duas repetições centrais do E01, um contraste Cliente-Edge, dois pares de reprodução, um bloco de cada fator E02-E04 e duas repetições alternadas de roteamento, totalizando 35 rodadas. A reserva de bytes anterior inclui o custo conservador de preparação e o tráfego das passagens já iniciadas.

## Resultados da matriz persistente

### E01 - Latência e cache

Cada célula central resume duas rodadas independentes de dois consumidores. A tabela usa a mediana das medianas por rodada, com playlists e segmentos no denominador. O contraste de acesso tem uma única rodada. O tratamento de atraso usa 25 ms por sentido no caminho selecionado.

| Condição | Tempo total baseline (ms) | Tempo total com atraso (ms) | TTFB com atraso (ms) | HIT por requisição | Demandas no Origin |
|---|---:|---:|---:|---:|---:|
| A · Origin direto | 5,67 | 81,43 | 51,77 | - | 10 |
| B · Sem cache | 8,89 | 104,02 | 52,43 | - | 10 |
| C · Cache frio | 8,43 | 89,63 | 53,95 | 50% | 5 |
| D · Cache quente | 7,41 | 7,64 | 1,86 | 100% | 0 |

No contraste único D com atraso no acesso Cliente-Edge, a mediana foi 102,26 ms no total e 51,62 ms até o primeiro byte. O Origin continuou com zero demandas. O cache evita o caminho Edge-Origin quando serve um HIT, enquanto a entrega ao consumidor ainda passa pelo enlace de acesso. A e B expõem percursos distintos. A aplicação equivalente de +50 ms nominais segmenta a análise, sem equiparar a topologia do Origin direto à do proxy.

Em relação ao Origin direto pareado, B apresentou 0% de offload, C apresentou 50% e D apresentou 100% na demanda, em bytes e requisições, nos dois tratamentos nominais. Os logs atribuíram 6.921.762 bytes de demanda em A e B e 3.460.881 em C. Em D, o aquecimento custou cinco GETs e 3.460.881 bytes no Origin. D continua vantajoso após contar o aquecimento nesse trace específico. Com preparação, o Origin transferiu os mesmos bytes de mídia de C nesta carga. Esses resultados dependem de dois consumidores pedirem os mesmos objetos. O aquecimento fica registrado com data e IDs próprios.

### E02 a E04 - Jitter, banda e perda

Há uma rodada por tratamento nesta passagem. As diferenças abaixo são descritivas. O efeito de cada parâmetro sobre a distribuição de latências fica limitado pelo tamanho de amostra e pelo compartilhamento do host.

- **E02, jitter.** Com 40 ms adicionais por sentido, a mediana de TTFB foi 81,59 ms com atraso fixo e 96,45 ms com jitter de 10 ms. O desvio-padrão dos TTFBs caiu de 26,04 para 22,87 ms nesta dupla de rodadas. A dispersão HTTP inclui fila, pedidos concorrentes e reutilização de conexão. O resultado não confirma a hipótese de aumento da dispersão HTTP. A calibração unidirecional do jitter pertence à 05.1.
- **E03, banda.** Com um consumidor, 2 Mb/s entregaram 1,89 Mb/s agregados. A 5 Mb/s, a taxa agregada foi 4,32 Mb/s com um consumidor e 4,74 Mb/s com três. A vazão de tempo de serviço dos segmentos por consumidor foi 3,96, 2,00 e 1,70 Mb/s. Esses valores usam janelas individuais e não se somam como vazão simultânea. Com três a 2 Mb/s, dois downloads chegaram ao timeout de 13 s e dois objetos planejados ficaram sem tentativa. A rodada de sete tentativas, cinco concluídas, falhou o critério de demanda integral. A taxa de corpos completos foi 1,09 Mb/s, com 1.364.016 bytes parciais adicionais. O recorte evidencia a restrição compartilhada e a falha sob o prazo testado.
- **E04, perda.** No baseline, a mediana de tempo total foi 8,68 ms. Com 1% configurado em ambos os sentidos, foi 10,64 ms. Ambos concluíram 18 pedidos. No tratamento, contamos 13 descartes nas filas e 201 segmentos retransmitidos de acordo com a diferença de `RetransSegs` nos namespaces do Edge e do gerador. No baseline, esse contador não aumentou. As sondas podem contribuir para o contador agregado. A granularidade da fila e a do TCP são diferentes. A medição não estima perda de quadros.

### E05 - QoE com 2 Mb/s

As sessões usam navegador real, perfis novos, Edge 01 inicialmente frio e zero clientes virtuais concorrentes. O portal seleciona o mesmo manifesto master. A condição fixa trava em 720p e a adaptativa permite escolha do HLS.js. O estado da fila foi confirmado antes da liberação. O início do Chrome deve ocorrer até 10 s após esse marco. A sessão fixa da primeira passagem começou 16,22 s depois e ficou inválida apesar de correlação de 47/47 objetos elegíveis. O motivo é anterior à análise de desempenho. A janela encerra a reprodução fixa que não chega ao fim, e o resultado conserva essa censura temporal.

Observamos um ponto cego no detector de stalls do portal. Na sessão válida fixa do segundo bloco, as 49 esperas com amostras mantiveram a estimativa de buffer entre 0,176 e 0,224 s nos mínimos por intervalo, acima do limite de 0,12 s. O contador estrito reportou zero. Os eventos `waiting`, `bufferStalledError` do HLS.js e `playing` mostraram esperas reais. A série do portal permanece intacta.

A análise complementar soma intervalos superiores ou iguais a 300 ms com `waiting` seguido de erro não fatal de esgotamento de buffer e retorno a `playing`. Pausas e seeks saem do conjunto. Esperas interrompidas pelo fim da janela são registradas à parte como censuradas à direita. A taxa complementar divide as esperas completas pela soma de reprodução ativa e esperas completas. Trata-se de um indicador derivado do player real, sensível aos eventos e separado da métrica estrita do portal. Seu contraste é descritivo. A estimativa de qualidade por tempo usa os intervalos amostrados por representação e pode incluir espera.

| Bloco | Qualidade | Startup (ms) | Primeiro quadro (ms) | Reprodução ativa (s) | Esperas corroboradas | Duração de espera (s) | Terminou |
|---|---|---:|---:|---:|---:|---:|---|
| 1 | 720p fixa, repetição | 4.356,10 | 4.356,80 | 98,61 | 49 | 73,23 | Não, janela encerrada |
| 1 | ABR, 480p observados | 2.898,00 | 2.905,80 | 167,87 | 0 | 0,00 | Sim |
| 2 | 720p fixa | 4.361,80 | 4.366,10 | 98,55 | 49 | 73,44 | Não, janela encerrada |
| 2 | ABR, 480p observados | 2.798,80 | 2.803,00 | 167,88 | 0 | 0,00 | Sim |

A repetição da fixa do primeiro bloco manteve o cenário congelado, perfil frio novo e o mesmo limite. O Chrome começou em +0,88 s. O par ABR desse bloco continuou válido e a falha original permanece no índice. Dentro dos dois pares, ABR reduziu a espera corroborada em 73,23 e 73,44 s e o startup em 1,46 e 1,56 s. A razão de espera complementar nas duas sessões fixas foi 42,61% e 42,70%. As médias de bitrate apresentado foram 3,291 Mb/s no fixo e 1,325 Mb/s no ABR. As sessões adaptativas escolheram 480p desde os primeiros quadros observados e não registraram troca durante esse tratamento estático. As trocas continuam registradas no piloto temporal.

O cruzamento CDP e Nginx confirmou 280/280 objetos elegíveis nas quatro sessões válidas. Todos foram MISS. O Resource Timing ao fim também cobriu os 280. Durante a própria reprodução, o portal confirmou 263/280, com as demais amostras em separado. Os últimos objetos elegíveis terminaram antes do início documentado da remoção do perfil, inclusive nas duas sessões fixas limitadas pela janela. A sessão inválida adicional preserva 47 objetos conciliados. Startup, primeiro quadro, buffer e bitrate vêm do player real. As quantidades e tempos dependem da fixture, da taxa emulada e dos limites do HLS.js neste laboratório.

### E06 - Seleção inicial em rede assimétrica

Foram seis rodadas válidas. Cada política recebeu duas repetições, uma com o acesso do Edge 01 degradado e outra com o acesso do Edge 02 degradado. O tratamento aplicou 45 ms por sentido. Cada rodada aqueceu os mesmos objetos nos dois Edges, registrou um cliente dirigido e submeteu quatro sessões automáticas após 17 s de estabilização da observação. O trace de cada bloco permaneceu equivalente entre políticas.

| Política | Sessões no Edge degradado | Sessões no outro Edge |
|---|---:|---:|
| Menor Latência | 0 | 8 |
| Adaptativa | 0 | 8 |
| Round Robin | 4 | 4 |

As latências medianas das amostras usadas nas decisões variaram entre 92,26 e 93,08 ms no Edge degradado e entre 1,51 e 2,71 ms no outro. Em 116 observações do gerador, a espera por admissão teve mediana de 29,69 ms e máximo de 302,32 ms. Essa espera ficou fora da duração que alimentou o Controller. As decisões guardam candidatos, janela, idade, métricas e pesos aplicados. Esses dados mostram reação da seleção inicial à assimetria. Afinidade manteve os consumidores na rota atribuída. O protocolo não expôs uma falha que exigisse failover nem um tratamento de migração proativa.

## Limites de interpretação

A execução é a unidade estatística e a rodada é a unidade de aleatorização dentro do bloco. A análise mostra médias, medianas, desvios e IQR quando disponíveis e diferenças pareadas, com denominadores no CSV. O tamanho amostral da recuperação limita inferência e percentis de cauda entre rodadas. Sucessos e falhas são relatados com os nomes e hashes preservados. Métricas recuperadas do Docker ficam fora da população quantitativa de rodadas com tratamento comprovado. Os pilotos temporais mostram adaptação funcional durante alterações reais, com atraso na aplicação.

O teste usa HTTP local e execução compartilhada pelo WSL2, Docker Desktop e Chrome. Estado das conexões, CPU, agendamento e filas podem interagir. O material sintético de 12 fps, sem áudio, representa conhecimento do percurso e do bitrate, com alcance limitado para outros perfis. A falha a 2 Mb/s com três consumidores caracteriza a janela e os timeouts definidos. Retransmissões, quedas de fila e jitter HTTP exigem novas repetições para estimativas precisas. As observações locais descrevem este protótipo de CDN. Medições sobre uma rota WAN ou sobre distâncias geográficas pertencem a protocolos distintos.

## Orçamento, validação e encerramento

A matriz persistente executou 35 rodadas e repetiu uma sessão E05 excluída. Foram 34 válidas e duas inválidas preservadas, incluindo a combinação de três consumidores a 2 Mb/s. Trinta e cinco execuções anteriores sobrevivem como evidência HTTP complementar. O orçamento total contabilizado, incluindo reservas conservadoras para os trechos parcialmente perdidos, foi de 6.769,44 s (112 min e 49 s) e 1.639.189.224 bytes (1,53 GiB). A passagem persistente principal levou 2.752,18 s. A repetição isolada levou 306,26 s. O máximo configurado na matriz foi de cinco clientes e cinco conexões do gerador, com um navegador na própria rodada e sem clientes virtuais concorrentes. O plano de recuperação consumiu menos que o teto de 120 min e 8 GiB.

Docker Desktop e Debian WSL2 executaram o ensaio em x86_64. As cotas por serviço constam do inventário. As amostras de `docker stats --no-stream` capturaram, entre outros picos instantâneos, 12,44% de uma CPU e 54,59 MiB no gerador, 10,78% e 9,34 MiB no Origin e 63,64% e 112,50 MiB no portal. As amostras observam janelas próprias do Docker. O Chrome medido foi a versão 158.0.8127.37. As figuras são produzidas com Matplotlib 3.11.0 e a análise tabular usa Python.

| Gate | Estado | Evidência |
|---|---|---|
| N05 | PASSOU no desenho de recuperação | 17 rodadas E01 válidas, seis de roteamento, dois pares QoE válidos e contrastes dirigidos de jitter, banda e perda. Gráficos e dados brutos vinculados ao protocolo. As questões sobre dispersão e múltiplos consumidores a 2 Mb/s ficam limitadas pelo recorte e pelas falhas observadas. |
| N06 | PASSOU | 3 testes de contrato e reconciliação, 7 do portal e 6 do Controller, além de checagens de sintaxe, verificação do inventário e dos perfis e preservação de artefatos. |

O Node no Windows não resolveu o caminho UNC dos testes. O teste foi executado com os mesmos arquivos copiados para um diretório temporário local. Um primeiro contêiner de testes do Controller ficou sem um diretório temporário gravável. A repetição usou um `tmpfs` local e manteve o repositório em leitura. Essas falhas de preparação foram preservadas. O inventário final registra a parada dos serviços, gerador, Chrome, processos NetEm e Runner. Os contêineres parados, volumes e dados de teste foram preservados. O corte atual usa exclusivamente dados locais e não inclui implantação ou Fase 06.

[Dados sanitizados, protocolo, gráficos e checksums da 05.3](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase05/20261129-053-campanha-rede)

## Reprodução

Use um laboratório por vez e uma cópia local do Chrome com Node disponível no Windows. O diretório de perfis temporários do Chrome deve estar montado no Debian em `EXPERIMENT_BROWSER_TMP`. O executor só aceita mídia local. Antes de iniciar, confirme que as redes de laboratório estão livres e espere qualquer transcodificação terminar.

~~~bash
mkdir -p "$HOME/.local/state/minicdn"
CAMPAIGN=$(mktemp -d "$HOME/.local/state/minicdn/phase05-3.XXXXXXXX")
chmod 711 "$CAMPAIGN"
docker network inspect minicdn-loadgen-044_lab minicdn-controller-ingress \
  --format '{{.Name}} internal={{.Internal}} endpoints={{len .Containers}}'
timeout -k 8s 10m python3 scripts/network_campaign/corpus.py "$CAMPAIGN/corpus"
python3 tests/network-campaign-unit.py
python3 scripts/network_campaign/run.py freeze "$CAMPAIGN/protocol.json" "$CAMPAIGN/corpus" \
  --counts 2 1 2 2 --browser-static
timeout -k 160s 115m python3 scripts/network_campaign/run.py run \
  "$CAMPAIGN/protocol.json" "$CAMPAIGN/corpus" \
  --workspace "$CAMPAIGN/lab" --evidence "$CAMPAIGN/campaign"
python3 scripts/network_campaign/analyze.py "$CAMPAIGN/lab" "$CAMPAIGN/campaign" "$CAMPAIGN/analysis"
~~~

Para exportar gráficos, repita a última linha com `--plots` num ambiente com Matplotlib existente. Para consolidar a repetição, acrescente `--continuation WORKSPACE PASTA_DE_EVIDÊNCIAS_DA_REPETIÇÃO`. A análise lê somente os artefatos. Preserve o JSON original e seu SHA-256 antes de rodar. Para reproduzir só um bloco, adicione `--only E01` ou o identificador da matriz. Use a reserva de orçamento do ensaio completo mesmo se optar por rodar blocos individualmente. Em reprodução ou revisão, consulte os cenários já congelados e o hash do corpus correspondente.

Caso seja necessário cancelar, envie SIGINT ao supervisor. No encerramento normal, o supervisor pede a parada do Runner e aguarda restauração. Para uma interrupção abrupta, consulte o job e o journal no mesmo workspace antes de usar recuperação. Não inicie outro laboratório nas mesmas redes. [Rotina de recuperação e confirmação](network-integration.md)

## Roteiro curto de demonstração

1. Mostre a topologia local e as setas Cliente-Edge e Edge-Origin. Explique que o atraso aplicado por NetEm soma tempo ao enlace emulado. A plataforma usa nós no mesmo host. Propagação depende do trajeto físico, transmissão depende de bits e taxa, e filas respondem à demanda e ao serviço disponível.
2. Use uma mídia pré-gerada. Mostre um MISS e um HIT e a reconciliação pelos IDs do Edge e Origin. Cache fresco elimina o salto para o Origin naquele objeto. O segmento ainda precisa atravessar a fila de entrega ao cliente. O offload compara requisições ou bytes no Origin com um par metodologicamente compatível.
3. Abra os gráficos de banda. O limite NetEm representa a capacidade agregada da fila. Throughput útil mede bytes de aplicação por tempo. Quando consumidores concorrem, espera e sobrecarga podem reduzir a vazão individual. Perda de pacote pode produzir retransmissão e demora de TCP. Jitter descreve variação temporal.
4. Mostre o buffer e a qualidade apresentada no Chrome. A reprodução consome mídia enquanto downloads reabastecem o buffer. Se ele se esgota, ocorre stall. O ABR pode reduzir bitrate para manter a reprodução e o roteamento escolhe o Edge de uma sessão. Atribua qualidade e stall aos indicadores observados e preserve efeitos não resolvidos como perguntas.
5. Use as figuras arquivadas para comparar as repetições. Faça uma reprodução breve apenas se o laboratório já estiver pronto. Encerre o supervisor ao concluir e confira `docker ps` e os endpoints da rede de laboratório.

## Perguntas de defesa

**Por que não somar diretamente a latência configurada ao tempo HTTP?** Uma conexão pode exigir vários intercâmbios antes e durante o GET. O tempo HTTP inclui fila, processamento e envio do corpo. Um HIT pode evitar os intercâmbios com o Origin. O tratamento adicionado e a resposta medida têm unidades semelhantes e significados diferentes.

**Um segmento com perda de pacote perde quadros?** O HLS deste projeto usa TCP, que retransmite dados. A recuperação pode atrasar a disponibilidade do segmento. O player mede os efeitos que chegaram à reprodução. Os registros de perda servem para caracterizar o tratamento aplicado.

**Por que usar rodadas como unidade?** Segmentos de um mesmo run compartilham conexões, filas, cache e condições do host. As estatísticas por rodada evitam tratar objetos dependentes como repetições independentes. Uma diferença pareada usa uma rodada de cada tratamento dentro do mesmo bloco.

**Qual efeito atribuir ao ABR e qual ao Controller?** ABR seleciona a variante do vídeo na sessão. O Controller seleciona o caminho inicial para novos consumidores. Fixamos o Edge no contraste de QoE e congelamos a qualidade virtual no contraste de roteamento.
