# Laboratório experimental e Experiment Runner

A 04.6 integra o portal, o Controller e o gerador em um perfil local. O Runner prepara e encerra experimentos. O motor HTTP da 04.4 continua responsável pelo trace, cliente assíncrono e limites reais. O navegador usa as portas de dados já definidas para os Edges. O plano de controle usa o FastAPI e um intercâmbio de arquivos JSON entre a interface e o processo do operador.

## Roteiros guiados no portal integrado

Abra o portal com `./start.sh`, selecione **Laboratório experimental** e escolha um cartão. O formulário recomenda mídia, clientes, tempo e tratamento. As ajudas **i** funcionam por mouse e teclado. Clique em **Revisar plano**, confira o resumo e execute. Os cenários com acesso experimental à VPS pedem autorização nesse ponto. O catálogo e a reprodução cotidiana têm seu próprio caminho HTTPS.

| Roteiro | O que variar | O que ler |
|---|---|---|
| Eficiência do cache | A, B, C e D, uma condição por vez | TTFB, tempo total, estados do cache e tráfego observado |
| Latência e distância | Enlace livre e atraso adicional por sentido | TTFB e perfil confirmado no kernel |
| Banda e congestionamento | Mesmo grupo e cache aquecido, com e sem limite de banda na saída | Vazão agregada e tempo HTTP |
| Jitter e perda | Mesmo atraso base, comparando jitter e perda em rodadas separadas | Tempos HTTP, drops do kernel e falhas |
| Streaming adaptativo | Mesma publicação e enlace, ABR ou qualidade fixa | Representação, bitrate, buffer e interrupções do player |
| Balanceamento | Mesma carga, parte dirigida ao Edge 01 e parte automática, trocando a política | Clientes automáticos distintos por rota e dados de entrega |
| Disponibilidade e failover | Observação de saúde e decisões do Controller | Saúde do processo, entrega diagnóstica e reatribuições registradas |

Para repetir uma condição, mantenha mídia, parâmetros e seed. **Preparar próxima condição** preserva a configuração do roteiro. **Ver resultados** abre a execução correspondente, com métricas, gráficos e exportação. O painel **Personalizado** concentra grupos, configuração avançada, importação de cenário e intervenção de rede permitida. A aba **Clientes virtuais** acompanha o tráfego durante a execução.

O roteiro ABR fica disponível no perfil isolado quando o catálogo tem uma publicação adaptativa. Inicie a rodada, clique em **Abrir player da rodada** durante a demanda e dê play. A comparação usa sessões reais. Em WAN, a cadência do gateway influenciaria a adaptação e os atrasos. O cartão de disponibilidade é observacional. A agenda do Runner ainda não executa uma falha focal confirmada.

### Proteções de carga

A janela WAN conserva o envelope global de 48 tentativas, 120 MiB, 12 minutos, uma conexão upstream, intervalo de 2 s e zero retries. Nos cenários científicos D e R, o Runner exige o aquecimento e a verificação dos objetos antes da demanda. Esses dois cenários aceitam cota informada no plano de até 8 clientes locais, 4 conexões do gerador e 10 requisições/s locais. Nos demais, a execução continua limitada a um cliente e uma conexão local. A janela conta buscas de preparação, aquecimento e eventuais MISS. O teto do gerador e o limite de banda NetEm são controles diferentes.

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

**Qual a diferença entre diagnóstico e disponibilidade de cache?** A sonda atravessa o upstream sem cache. Um Edge pode ter processo ativo e ainda conseguir servir objetos armazenados durante falha do Origin. O Controller atual restringe novas escolhas quando a sonda de entrega falha.

**Por que a interface não controla Docker?** O processo do operador é o único componente que usa o socket local. A interface envia operações tipadas, auditáveis e limitadas ao workspace.

[Diretivas oficiais do proxy Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_cache) · [Validação](validation.md#fase-046--laboratório-experimental)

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
