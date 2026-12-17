# Laboratório experimental e Experiment Runner

O laboratório integra o portal, o Controller e o gerador em um perfil local. O Runner prepara e encerra experimentos. O gerador HTTP executa a sequência de requisições, gerencia os clientes assíncronos e aplica os limites de carga. O navegador usa as portas de dados já definidas para os Edges. O plano de controle usa o FastAPI e um intercâmbio de arquivos JSON entre a interface e o processo do operador.

## Roteiros guiados no portal integrado

Os painéis rápidos em Streaming permitem tocar a mídia publicada na VPS, adicionar clientes com **+**, retirá-los com **−** e compartilhar o limite de banda com o vídeo no mesmo Edge. Use **Restaurar** no painel para encerrar os virtuais. Nos ensaios rápidos o gerador recebe uma cota WAN automaticamente. Os roteiros com protocolo congelado e os recortes reaproveitáveis continuam em Avançado. [Operação e limites](wan-integration.md#clientes-rápidos-durante-a-reprodução)

Abra o portal com `./start.sh`, selecione uma mídia em **Streaming** e dê play por um dos Edges. Os ícones da coluna direita abrem os componentes do pacote de painéis rápidos. Os ícones têm ajuda contextual ao passar o mouse. **Avançado** concentra os formulários de preparação, planejamento e grupos. **Resultados** mantém os arquivos de cada rodada.

- **ABR, banda, latência, jitter e perda.** Escolha o preset ou ajuste o valor e clique em **Aplicar**. O Runner verifica o perfil no kernel. A intervenção do ABR fica no sentido Edge → navegador. Durante o uso HTTPS direto, só os enlaces locais Cliente-Edge estão disponíveis. Se estiver no Origin da VPS, use **Trocar para Edge 01** para abrir uma nova sessão explicitamente. O tratamento mantém a reprodução já iniciada pelo Edge. **Restaurar** retira o perfil desse painel. Há uma fila experimental ativa por vez. Uma nova aplicação substitui o perfil anterior. O perfil rápido tem validade de três minutos e, quando vinculado ao player, o fim da sessão solicita a restauração.
- **Clientes virtuais.** Escolha o destino e use **+** e **−** com a mídia já selecionada. A interface mostra os ativos e o gerador registra entradas e saídas. Os dados ficam em `quick-runs/`. No perfil WAN, somente os MISS dos virtuais usam a saída contabilizada. [Operação e limites](wan-integration.md#clientes-rápidos-durante-a-reprodução)
- **Cache.** **Solicitar / repetir** faz dois GETs do primeiro segmento da mesma representação em uma zona experimental isolada. O painel mostra os estados e o tempo efetivamente observados. No perfil WAN, encerre o vídeo e autorize a janela indicada antes do ensaio, pois a troca para o gateway depende de recriação dos Edges.
- **Balanceamento e disponibilidade.** A política vale para novas sessões automáticas. O atraso opcional aplica-se ao enlace do Edge escolhido. **Atualizar estado** consulta as observações do Controller. A área CDN conserva os diagnósticos e o histórico de decisões.
- **Preparação opcional.** **Preparar aula** é útil para repetir um recorte aquecido em qualidades diferentes ou isolar demanda WAN. O painel ABR também atua em uma reprodução normal iniciada pelo Edge, com a mídia e o player já abertos.

| Roteiro | O que variar | O que ler |
|---|---|---|
| Eficiência do cache | A, B, C e D, uma condição por vez | TTFB, tempo total, estados do cache e tráfego observado |
| Latência e distância | Cliente-Edge ou Edge-gateway local, com cache frio ou aquecido | TTFB, estado do cache e perfil confirmado no kernel |
| Banda e congestionamento | Um ou vários clientes em cache aquecido, com e sem limite na saída | Vazão agregada, vazão dos segmentos por cliente e tempo HTTP |
| Jitter e perda | Mesmo atraso base, comparando jitter e perda em rodadas separadas | Tempos HTTP, drops do kernel e falhas |
| Streaming adaptativo | Mesma publicação e enlace, ABR ou qualidade fixa | Representação, bitrate, buffer e interrupções do player |
| Balanceamento | Mesma carga, parte dirigida ao Edge 01 e parte automática, trocando a política | Clientes automáticos distintos por rota e dados de entrega |
| Disponibilidade e failover | Observação de saúde e decisões do Controller | Saúde do processo, entrega diagnóstica e reatribuições registradas |

Para repetir uma condição, mantenha mídia, parâmetros e seed. **Preparar próxima condição** preserva a configuração do roteiro. **Ver resultados** abre a execução correspondente, com métricas, gráficos e exportação. **Avançado** concentra grupos, importação de cenário e configuração científica. O ícone **Clientes virtuais** acompanha o tráfego durante a execução.

### Acompanhar a rodada

O painel **Execução** mostra preparação, aquecimento, demanda e restauração. Nos roteiros HTTP, selecione uma requisição para ler o caminho observado, o estado do cache e os tempos daquele objeto. O mapa mostra os clientes ativos por rota com base no gerador. No balanceamento, as decisões vêm do Controller e incluem o motivo da escolha. Nas rodadas WAN, o contador durante a demanda vem do gateway e inclui as consultas que ele mede nessa janela. Consultas atribuídas à origem aparecem quando há correlação suficiente. Um MISS sozinho não informa quantas consultas chegaram à VPS.

Ao revisar **Streaming adaptativo**, confira a estimativa de playlists, segmentos por representação, bytes e tempo. O portal usa o catálogo existente e não consulta os objetos para estimar. O valor de tempo soma o espaçamento WAN e uma margem de 1 s por GET. Os manifestos confirmam os objetos antes de transferir os segmentos. O Runner apresenta contadores de preparação e de verificação, além do saldo da janela. Encurte o recorte ou selecione mídia com menos segmentos se o orçamento estiver apertado.

Clique em **Reproduzir recorte** quando o cache estiver confirmado. O mesmo player HLS permanece em Streaming, ao lado do buffer, da qualidade e da vazão. Em **Intervir na rede**, ajuste a banda e aguarde a confirmação do kernel. A ordem recebida, o perfil confirmado e a restauração aparecem no histórico. As alterações afetam exclusivamente o enlace de entrega do Edge usado pelo vídeo.

Latência, jitter e perda permitem edição durante rodadas exploratórias frias. Nos grupos exploratórios locais, reserve um teto acima do grupo inicial para usar os botões de adicionar e remover consumidores. As rodadas científicas mantêm o plano congelado. Os grupos WAN preservam a concorrência autorizada. Em Resultados, expanda **Recursos, diagnósticos e arquivos** para consultar CPU, memória e exportações.

**ABR com mídia da VPS.** Escolha a mesma publicação e a mesma qualidade fixa de referência em duas rodadas. Use o mesmo Edge, o mesmo recorte e a mesma condição de rede. Em **Qualidade automática**, o HLS.js faz a seleção. O Runner aquece o manifesto principal, as playlists filhas e o recorte mais 12 s de margem para cada variante. A preparação tem teto próprio de 120 s e 32 MiB. Segmentos mais curtos e mais variantes exigem mais tentativas para o mesmo recorte. Cada GET inicial deve ser MISS e cada verificação HEAD deve ser HIT. Os hashes em `warm.json` descrevem os bytes observados no aquecimento. Se faltar um objeto, a rodada para ou registra falha de reprodução. Na WAN, o Runner bloqueia a saída experimental antes de iniciar o player. Durante a demanda, clique em **Reproduzir recorte**. O portal aplica a fonte e a qualidade declaradas. O progresso e os controles ficam ao lado do vídeo em Streaming. Os gráficos mostram buffer, bitrate, estimativa do ABR e vazão quando observados. Um recorte curto pode terminar sem mudança de qualidade ou interrupção.

**Leitura dos resultados.** HIT em uma rodada com cache aquecido representa entrega local do objeto. O tempo percebido em A/B/C pode incluir a espera de admissão do gateway de experimento. Os resultados mostram essa espera separadamente do tempo da consulta HTTPS até os cabeçalhos após admissão. Esse último inclui trânsito WAN, conexão e processamento. No enlace Edge-Origin, o NetEm atua na perna local entre Edge e gateway. Cliente-Edge continua no caminho mesmo durante HITs. Em WAN, os logs registram as requisições que cruzaram o gateway. Qualquer offload exato exige também evidência equivalente no Origin. Perda IP, drops da fila e retransmissões TCP possuem denominadores distintos. A retransmissão vem dos contadores dos namespaces locais quando coletada.

### Proteções de carga

Na rodada de ABR WAN, inicie um Play por rodada. O Runner aceita a solicitação enquanto restar tempo para todo o recorte e 5 s de margem. O startup começa após a confirmação. O evento `experimental_play_admitted` guarda o tempo anterior de controle. Em **Resultados**, `browser-requests.json` cruza os IDs do player com os GETs dos Edges e registra as correspondências e divergências. A coluna `browser_transport` mantém a classificação do navegador. Requisições sem evidência suficiente continuam inconclusivas.

### Campanha W2 · recorte de 72 s

Abra **Streaming → Avançado → W2 · ABR e concorrência**. Encerre o streaming em curso. Selecione uma publicação com as variantes 360p, 480p e 720p, com pelo menos 84 s em cada playlist, e escolha um Edge. Mantenha a mesma versão, o Edge, a configuração do Chrome e a posição inicial nas seis condições. O recorte cobre 72 s de relógio desde o primeiro `playing`, com 12 s adicionais de mídia preparada para o buffer.

1. Clique em **Autorizar janela de preparo**, informe a cota autorizada e abra a janela. Clique em **Preparar 72 s**. Com três variantes e segmentos de 2 s, as playlists podem exigir 130 GETs de mídia. Consulte o total real que o Runner extrai dos manifestos.
2. Se o painel indicar que aguarda outra janela, espere o término da anterior. Autorize a próxima e clique em **Continuar preparo** mantendo publicação e Edge. O Runner seleciona a mesma zona e reconfirma localmente o tamanho, SHA-256 e HIT. Só os objetos que faltam podem consultar a VPS. O teto total de corpos retidos na zona é 56 MiB. Escolha outra publicação se o corpus exceder esse valor. Cada lote conserva o registro de GETs e os medidores de abertura e fechamento em `preparation.json`. Some essas diferenças ao orçamento acumulado autorizado da campanha.
3. Quando aparecer **Cache verificado**, selecione o recorte e a condição na W2. Para medir sem clientes, use **A** para ABR em baseline, **B** para ABR com taxa limitada, **E** para 720p fixa em baseline e **F** para 720p fixa sob a mesma taxa de B. Use **C** para ABR com taxa e dois clientes de 360p no mesmo Edge a partir de 15 s até o fim. Use **D** para repetir C com retirada aos 40 s e taxa mantida. Use a mesma taxa congelada em B/C/D/F. O valor inicial de 3,5 Mb/s é referência para o piloto.
4. Clique em **Iniciar condição**, espere a revalidação local e clique uma vez em **Reproduzir recorte**. O Runner sela a saída WAN antes de revalidar e mantém o selo até a restauração. C/D usam a fila `510:2` do Edge para os destinos do ingresso TCP e do gerador. Entradas e saídas são programadas pelo Runner a partir do evento `playing`. Acompanhe vídeo, buffer, qualidade e grupos na área de execução. Ao intervir manualmente com pausa ou busca, a sessão é registrada como interrompida.
5. Para exportar, abra **Resultados**, selecione o ID da rodada e expanda **Recursos, diagnósticos e arquivos**. Exporte `browser.json`, `browser-requests.json`, `w2.json`, `w2-controller-final.json`, `requests.jsonl` e `events.json` do gerador quando aplicáveis, `edges.jsonl`, `network.json`, `controller.json`, `wan-demand-start.json` e `wan.json`. Os registros de aquecimento ficam na rodada de cada lote. Preserve também `warm.json`, os dados de restauração e os resultados que não satisfizeram a verificação. Uma mudança de qualidade ou a ocorrência de interrupções são desfechos.

Para coleta científica, valide em piloto a elegibilidade do corpus, a taxa, os filtros e contadores, o HIT, a cobertura de atribuição e a sobreposição de tráfego. Congele os parâmetros e a ordem contrabalançada antes dos seis blocos do protocolo. A preparação fracionada e o controle do Runner não constituem resultados experimentais.

**Validação local de 08/12/2026.** Os testes `tests/experiment-w2-unit.py` e `tests/wan-gateway-unit.py` verificaram 130 objetos sintéticos distribuídos entre janelas, retomada após perda de um objeto, agenda de entrada e retirada e recusa após perda do selo. O gerador real fez GETs em um servidor HTTP de teste em loopback, em contêiner descartável sem rede externa. Em um namespace descartável, o kernel encaminhou pacotes para os dois endereços ao mesmo qdisc `511:`, filho de `510:2`. A reprodução completa pelo portal com mídia da VPS fica para o piloto autorizado.

Configure a autorização ao revisar o plano. Os valores iniciais são 48 tentativas, 120 MiB e 12 min. Os limites da interface e do executor são 120 tentativas, 240 MiB e 25 min por janela. Só abra uma janela com a cota que o operador autorizou para a atividade. Todo o aquecimento, a preparação e a demanda WAN compartilham a cota. A admissão mantém uma conexão upstream, intervalo de 2 s e zero retries. Uma janela em vigor não pode ser renovada. Fora do experimento, o catálogo e o streaming conservam o caminho HTTPS direto.

D e R científicos aceitam até 8 clientes locais, 4 conexões do gerador e 10 requisições/s, com saída WAN bloqueada depois dos HITs verificados. A rodada ABR guiada comum usa um navegador e nenhum cliente virtual. C e D da W2 usam também dois clientes virtuais locais, com a saída selada. As demais condições mantêm um cliente e uma conexão experimental. `wan-demand-start.json` e `wan.json` comprovam a diferença de tentativas e bytes durante demanda. Configure uma cota pela CLI com `python3 scripts/experiment.py wan-open "$LAB" --attempts 48 --mib 120 --seconds 720`.

### Demonstração em até 20 minutos

| Tempo | Demonstração |
|---|---|
| 0-3 min | Execute `./start.sh` antes da apresentação. Abra o portal e mostre o catálogo e uma reprodução curta pelo Edge. |
| 3-8 min | Use **Solicitar / repetir** em cache frio com a cota aprovada. Abra resultados comparáveis previamente salvos de A/B/C/D para explicar TTFB, MISS e HIT. |
| 8-12 min | Com ABR em reprodução, aplique um preset de banda no painel rápido e restaure. Mostre a qualidade e o buffer observados. Compare o buffer e a representação apresentada. |
| 12-16 min | Em Balanceamento, mostre grupos dirigidos e automáticos e compare as distribuições. Em Infraestrutura CDN, diferencie saúde Nginx de disponibilidade de entrega. |
| 16-20 min | Mostre as filas restauradas, exporte resultados e execute `./stop.sh`. |

Prepare o build e as exportações antes da apresentação. Use a menor cota autorizada capaz de cobrir a mídia selecionada. Se um ensaio WAN ainda estiver pendente, identifique o ambiente de cada evidência apresentada.

## Perfil manual legado com Origin configurado na VPS

No Debian WSL2, a configuração compartilhada `.env.edges` define o Origin do projeto. Veja o valor local antes de iniciar casos manuais. O portal oferece Streaming com as fontes configuradas. Os controles de carga e o Runner ficam desabilitados.

~~~bash
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml up -d --wait
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml up -d --build --wait
# Parada do perfil de uso normal
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml stop
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml stop
~~~

Acesse [127.0.0.1:8090](http://127.0.0.1:8090). Somente um dos perfis usa a porta 8090 de cada vez. O lançamento do Runner falha se as portas ou redes dedicadas do laboratório estiverem ocupadas. Decisões de parada dos serviços de uso normal pertencem ao operador.

## Preparar o laboratório isolado

Gere o corpus sintético uma vez. Guarde os valores de `FIXTURE` e `LAB` para reutilizar o mesmo corpus e histórico. O operador pode aproveitar a fixture sintética da 04.4, que já possui a versão 44 usada nos exemplos. Antes da apresentação, prepare imagens, corpus e workspace. A demonstração só usa playlists e segmentos existentes.

~~~bash
export FIXTURE=$(mktemp -d /tmp/minicdn-corpus.XXXXXX)
PYTHONPATH="$PWD/media-manager" python3 tests/portal_fixture.py generate "$FIXTURE" 00000000000000000000000000000044
chmod a+rX "$FIXTURE"
chmod -R a+rX "$FIXTURE/public"
export LAB="$(mktemp -d /tmp/minicdn-experiment.XXXXXX)/lab"
python3 scripts/experiment.py init "$LAB" --fixture "$FIXTURE"
python3 scripts/experiment.py serve "$LAB" --netem
~~~

O Runner bloqueia o workspace, reutiliza as duas bridges validadas e sobe o projeto identificado em `workspace.json`. O projeto usa o overlay `compose.experiment.yml`. A topologia de dados é interna e ambos os upstreams efetivos devem ser `http://origin`. Apenas o ingresso publica as portas 8090, 47080, 47089, 47181 e 47182, no loopback. Para desligar o laboratório, use **Ctrl+C no Runner**. O processo aguarda fechamento do gerador, restaura a seleção de cache e para seu projeto. Os resultados e históricos permanecem acessíveis pela CLI após a parada. Para preservá-los após limpezas do sistema ou reinício, escolha desde o início um workspace persistente fora de /tmp. Para reabrir o histórico na interface, execute `serve` no mesmo workspace. Use `--no-build` se as imagens desse projeto já estiverem disponíveis e corresponderem à revisão desejada.

### Interface

1. **Streaming** abre HLS real e registra fontes, buffer, bitrate e requisições. Durante uma exploração, a reprodução exige autorização no plano, com sessão e resultados vinculados ao ID do experimento.
2. **Infraestrutura CDN** mostra saúde e decisões do Controller. O indicador visível nas áreas declara o ambiente, upstream verificado, seleção atual de cache e idade da amostra do Runner.
3. **Clientes virtuais** monta os grupos, com mídia, versão, perfil fixo, chegada, carga e política. A exploração aceita adicionar, redimensionar e encerrar grupos na mesma execução. O estado live vem do gerador, incluindo distribuição de rotas, bytes, cache e tentativas.
4. **Laboratório experimental** valida o orçamento, importa e exporta o cenário, alterna entre estados e recupera o estado final depois de cancelar. Os quatro enlaces da Fase 05 aparecem como planejamento. Cada evento de rede no JSON aceita `link`, `at_s`, `delay_ms`, `jitter_ms`, `loss_pct` e `mbps`. São metadados nessa etapa, com rede efetiva de baseline.
5. **Resultados** consulta estado, grupos, latências, cache, origens de dados, curvas simples e arquivos brutos. A comparação exige execuções concluídas e a mesma chave de comparabilidade. Falhas, cancelamentos e dados parciais permanecem visíveis.

### CLI

No segundo terminal Debian, use o mesmo caminho de workspace. A interface e a CLI encaminham comandos ao mesmo Runner.

~~~bash
python3 scripts/experiment.py submit "$LAB" scenarios/experiments/A.json --wait
python3 scripts/experiment.py submit "$LAB" scenarios/experiments/exploratory.json
# Copie o ID devolvido no recibo
RUN=cole-o-id
python3 scripts/experiment.py status "$LAB" "$RUN"
python3 scripts/experiment.py group "$LAB" "$RUN" resize fixo 1
python3 scripts/experiment.py cancel "$LAB" "$RUN"
python3 scripts/experiment.py export "$LAB" "$RUN" r1 requests.csv > /tmp/requests-046.csv
~~~

**Recuperação.** Se o processo for encerrado inesperadamente, reabra o mesmo workspace com `python3 scripts/experiment.py serve "$LAB" --recover --no-build`. A trava de processo anterior precisa ter sido liberada. O Runner cancela o ID ativo, tenta copiar os dados parciais, restaura a zona padrão e conserva a execução como `failed`. Uma execução incompleta nunca vira sucesso.

## Como o Runner prepara a medição

`portal/lab/contract.py` valida os limites do envelope local. A aprovação não é concedida por campos do cenário. Os grupos e as cotas passam pelo schema nativo e pela API interna do gerador antes da demanda. O modo científico usa grupos fixos, até três repetições, proíbe alterações live e bloqueia execução concorrente. O modo exploratório admite grupos automáticos e ações com UTC e ID. Para o protocolo A/B/C/D da 04.6, use Streaming na exploração separada. O modo científico reserva a demanda ao gerador.

1. Gravar `planned` e o cenário versionado no histórico.
2. Em `preparing`, verificar projeto, rótulos, redes, portas e upstream. Solicitar ao motor um plano sem demanda. Essa etapa só lê catálogo e manifestos no Origin. Confrontar SHA-256 dos caminhos selecionados com os arquivos sintéticos.
3. Selecionar uma condição de cache. **A** usa o Origin direto. **B** usa os destinos Edge definidos nos grupos fixos, com cache desabilitado em ambos os nós. **C** e **D** usam zonas novas com diretórios por rodada separados da zona normal. O Nginx valida o include e recarrega. `/_diag/cache` confirma a seleção efetiva.
4. Em **D**, durante `warming`, fazer exatamente um GET por par Edge/objeto do plano e conferir SHA-256 e MISS. A verificação faz HEAD no mesmo objeto e exige HIT. As duas listas ficam em `warm.json`. Na condição **C**, a primeira ocorrência por par Edge/objeto deve apresentar MISS na demanda.
5. Salvar baseline e executar o mesmo trace por meio de `Run`. O trace congela objetos, ordem, versões, perfis, seed e instantes. A usa o Origin e B/C/D conservam os destinos declarados. As rotas ficam fora da identidade do trace. A comparação de duas condições de Edge verifica a chave de distribuição dos grupos. Os limites do gerador prevalecem.
6. Em `stopping`, o DELETE da API interna aguarda tarefas e conexões. A coleta copia artefatos, fecha o coletor e restaura a zona de uso normal. A saída persistida é `completed`, `failed` ou `cancelled`.

O navegador de laboratório usa `Cache-Control: no-store` downstream nos Edges. A política não muda a chave nem força BYPASS. A leitura direta do Origin local pede recarregamento no navegador quando o perfil experimental está ativo. O loader não aplica esse parâmetro ao Edge. Os HITs acumulados e as proporções usam somente requisições 200 elegíveis com transferência pela rede confirmada. Volume observado é separado por rede, cache do navegador ou entrega sem confirmação. O X-Request-ID do Origin remoto continua pendente de autorização.

## Resultados e atribuição

O histórico fica sob `public/runs/<id>/`. `r1` e próximas rodadas guardam `trace.json`, `manifest.json`, `summary.json`, tentativas CSV/JSON/JSONL, estados dos clientes, amostras do event loop, `cache.json`, `corpus.json`, `warm.json` quando aplicável, logs JSONL por papel e `attribution.json`. Além dos dados de demanda, os logs preservam a preparação, a janela UTC e registros não associados. As sondas diagnósticas usam caminhos separados do corpus.

Os logs do Origin mantêm seu próprio ID e o ID recebido do Edge. O Runner confere caminhos e bytes do cliente com logs. Ele contabiliza tentativas reais no Origin por ID, incluindo mais de uma linha de upstream quando houver. Offload exige baseline **A** completo, chave igual, logs reconciliados e denominador positivo. A fórmula é `100 × (1 − demanda_no_Origin_do_caso / demanda_no_Origin_da_baseline)`, por requisições e por bytes. Tráfego sem associação, tentativas incompletas, perda de logs e execuções exploratórias suspendem o cálculo.

O coletor do operador usa `docker stats --no-stream` nos IDs verificados do projeto. O intervalo alvo é 2 s e cada amostra tem timestamp e cotas. O percentual do Docker é em unidades de um núcleo. Divida pela cota em núcleos para obter percentual da capacidade cedida ao serviço. A espera da CLI pode alongar o intervalo. Memória é convertida para bytes. Serviços sem amostra aparecem indisponíveis. O backend e o navegador não possuem socket Docker.

## Roteiro de demonstração

Prepare HLS e imagens antes da defesa. Abra Streaming e mostre uma reprodução e os cabeçalhos observados. Abra Infraestrutura CDN e explique conexões versus sessões. Importe `scenarios/experiments/exploratory.json`, rode e ajuste um grupo enquanto acompanha a distribuição. Cancele e mostre a liberação acompanhada pela interface. Em Resultados, compare dois pilotos congelados e abra trace, logs e aquecimento para explicar a separação de fases. Os pilotos servem à demonstração do método. A campanha quantitativa fica na 04.7.

## Perguntas para a defesa

**Por que cache frio usa um diretório novo?** O isolamento permite reproduzir MISS sem apagar o cache de uso normal. A zona original volta ao fim.

**Por que guardar o trace e o cenário?** A seed e o cenário descrevem a intenção. O trace congela as escolhas e permite detectar mudança de carga entre condições.

**Por que aquecer todas as variantes antes de limitar Cliente-Edge?** Assim a escolha do HLS.js pode ocorrer usando as representações disponíveis, e qualquer efeito local medido inclui a fila do enlace de entrega. Consultas à VPS e espera de admissão ficam na preparação. Um piloto curto pode confirmar o mecanismo sem observar troca de qualidade.

**Qual a diferença entre diagnóstico e disponibilidade de cache?** A sonda atravessa o upstream sem cache. Um Edge pode ter processo ativo e ainda conseguir servir objetos armazenados durante falha do Origin. O Controller atual restringe novas escolhas quando a sonda de entrega falha.

**Por que a interface não controla Docker?** O processo do operador é o único componente que usa o socket local. A interface envia operações tipadas, auditáveis e limitadas ao workspace.

[Diretivas oficiais do proxy Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_cache) · [Validação](validation.md#fase-046---laboratório-experimental)

## Arquivos principais

~~~text
compose.experiment.yml
scenarios/experiments/          # A/B/C/D e exploração
portal/lab/                    # contrato e API local
portal/static/lab.mjs          # grupos, Runner, resultados e exportações
scripts/experiment.py          # CLI, recuperação e ciclo de vida
scripts/experiment_docker.py   # verificação do projeto e coleta autorizada
scripts/experiment_records.py  # SHA-256, correlação e offload
tests/run-phase04-6.sh         # pilotos e testes dirigidos
~~~

O primeiro ensaio D05 da 04.6 continua como caso de estudo. A reprodução inicial foi observada antes da parada do Edge, e a retomada permaneceu sem confirmação. As conclusões sobre interrupção e posição pós-troca aguardam medição. [Ensaio complementar](validation.md#d05--failover-dirigido-com-reprodução-real)

### Preparação da campanha após a 04.6.1

Monte B, C e D a partir do mesmo plano de grupos fixos. Para A, mantenha o plano de demanda e deixe o contrato selecionar o Origin. Arquive ambos os hashes de comparação, a revisão e a topologia do bloco. O teto de três rodadas é por run. Para cinco execuções independentes, submeta runs de uma rodada na ordem sorteada previamente e salve o índice do bloco fora do cenário. A comparação de políticas automáticas exige um protocolo próprio, porque o científico atual reserva a matriz ao roteamento fixo. [Diagnóstico e reprodução](performance-stability.md#runner-e-comparabilidade-científica)

## Modo científico de roteamento

A condição `R` usa o mesmo Runner e motor. O contrato exige um run científico local de uma rodada, um grupo automático e carga dirigida. O perfil de rede opcional é um único atraso bidirecional estático no acesso a um Edge, confirmado antes da demanda. O navegador fica fora de R. O Runner reinicia somente o Controller do projeto isolado para obter uma geração nova de reservas e decisões. O cache aquece o conjunto integral nos dois Edges, a política varia por condição e o trace recompilado precisa ser o mesmo. A API devolve somente destinos internos autorizados. As decisões do run ficam em `r1/routing.json`.

Antes da demanda congelada, a recarga de workers encerra o pool upstream anterior sem descartar os objetos aquecidos. O registro guarda os PIDs antes e depois. Em cache frio, comprovar um MISS por par Edge/objeto é mais robusto sob cache lock do que ordenar pelo instante de admissão do cliente. [Protocolo](benchmark-protocol.md)


## Calibração separada da 05.1

A CLI de emulação usa uma geração descartável dos serviços locais e o schema de perfil fica versionado. As operações `apply`, `status`, `verify` e `reset` são realizadas pelo operador. O Runner e os controles de interface mantêm o contrato anterior. [Procedimento independente](network-emulation.md)


## Integração local das condições de rede na 05.2

Use `serve --netem` para habilitar perfis reais no Runner. O schema 2 do cenário usa o perfil NetEm v1. Os planos v1 sem eventos continuam em baseline. A preparação de cache termina antes do início da agenda. As execuções registram perfil solicitado, aplicação, observações e restauração no artefato de rede. [Operação da 05.2](network-integration.md)


## Rodadas 05.3

O supervisor local congela os cenários, acompanha orçamento e registra as rodadas inválidas. Na comparação ABR, cada rodada de exploração começa com o Edge 01 frio, um perfil novo do Chrome e uma sessão autorizada. A lista de grupos pode ser vazia nesse caso. As duas modalidades compartilham mídia, estado inicial, duração e tratamento. [Comandos e critérios](network-campaign.md)
