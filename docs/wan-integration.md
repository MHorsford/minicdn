# Operação integrada com Origin remoto — 05.4

Use o [portal local](http://127.0.0.1:8090) para streaming, distribuição, clientes virtuais, configuração de rede e consulta às execuções. O Origin e o Media Manager permanecem na VPS. O portal não recebe credenciais administrativas.

## Arquitetura e auditoria

~~~mermaid
flowchart LR
  P["Portal e Controller locais"] --> R["Experiment Runner no Debian"]
  R --> Q["Auxiliares NetEm locais"]
  B["Player ou gerador HTTP"] --> E1["Edge 01 / cache"]
  B --> E2["Edge 02 / cache"]
  B --> G["Gateway local de orçamento"]
  E1 --> G
  E2 --> G
  G -->|"HTTPS com SNI e CA do sistema"| V["Origin na VPS"]
  M["Media Manager na VPS"] -->|"publica HLS"| V
~~~

| Restrição anterior | Integração 05.4 |
|---|---|
| Runner, Nginx e NetEm exigiam o endpoint lógico `origin` | `compose.wan.yml` substitui o serviço de fixture pelo gateway no mesmo IP e alias da bridge de laboratório. |
| Contrato e verificação confiável exigiam `environment=local` | O Runner valida o perfil `wan` no workspace, confere serviços, rede, bindings em loopback e upstream efetivo do Nginx. |
| Bridge interna sem saída | Somente o gateway tem saída HTTPS autorizada para o hostname configurado. O ingresso publica portas locais e encaminha a destinos internos fixos. |
| Catálogo e SHA-256 dependiam da fixture | O gateway consulta a API real. Para um trace congelado, o Runner lê cada objeto por caminho direto, mede tamanho e calcula o SHA-256 de referência. |
| Sonda poderia buscar um objeto remoto periodicamente | O diagnóstico via Edge consulta um estado local de resposta bem-sucedida recente. O Controller também usa páginas de catálogo já obtidas. A idade e a origem dessas observações importam. |
| Atribuição dependia de logs do Origin local | O gateway registra o que foi observado na fronteira HTTPS. A atribuição se identifica como `https_gateway` e não emite offload exato da VPS. |

O caminho A do Runner é sem Edge, via gateway local, e conserva o HTTPS verificado no trecho WAN. Os caminhos B/C/D usam os Edges com cache desligado, zona experimental fria e zona experimental aquecida. Os Edges mantêm caches independentes. O alias de rede `origin` é um ponto de conexão interno. Em uso WAN ele endereça o encaminhador de orçamento, que valida o certificado da VPS com SNI e mantém uma conexão HTTPS reutilizável. Clientes e Edges transferem HLS sem passar pelo FastAPI.

A sonda local via Edge pode indicar a latência do enlace de acesso emulado e o estado recente da última entrega WAN. Ela não mede o RTT da VPS e não confirma que um objeto específico está presente no cache. Uma decisão de rota automática depende de amostras válidas e recentes. As políticas e os pesos permanecem os do Controller anterior.

## Primeiro uso e parada

No Debian, com Docker Desktop disponível, configure em `.env.edges` a variável `EDGE_UPSTREAM` com o URL HTTPS dedicado ao Origin. O valor fica no computador do operador. Os dois scripts já existentes no computador do responsável podem delegar ao mesmo comando versionado. Em outro checkout, crie os wrappers uma vez, se ainda não existirem.

~~~bash
cd ~/projects/minicdn
test -e start.sh || printf '%s\n' '#!/usr/bin/env bash' 'exec bash "$(dirname "$0")/scripts/platform.sh" start' > start.sh
test -e stop.sh || printf '%s\n' '#!/usr/bin/env bash' 'exec bash "$(dirname "$0")/scripts/platform.sh" stop' > stop.sh
chmod +x start.sh stop.sh
./start.sh
~~~

Abra o portal, vá a **Laboratório experimental** e abra a **janela WAN moderada**. A abertura explícita libera as consultas ao catálogo e à mídia. A mesma interface oferece as áreas **Streaming**, **Infraestrutura CDN**, **Clientes virtuais**, **Laboratório experimental** e **Resultados**. Aguarde o catálogo real e configure um consumidor no envelope moderado. Evite iniciar uma tarefa manual de mídia enquanto estiver executando o experimento. A VPS continua administrada pelo painel de publicação já implantado.

~~~bash
./stop.sh
~~~

Os scripts usam o workspace `~/.local/state/minicdn/platform-wan` por padrão. Registros locais, estado do executor, logs, cotas e resultados persistem. O `start.sh` recupera o projeto identificado no workspace. O `stop.sh` pede término ao PID comprovadamente pertencente ao Runner e aguarda a limpeza. Se houver contêineres do próprio workspace sem processo identificado, volte a iniciar para acionar recuperação e, depois, pare. A fixture local da 05.3 continua disponível pelo procedimento explícito daquele relatório. Use outro workspace e execute os dois perfis em momentos distintos, porque compartilham portas de laboratório.

## Emulação e limites

A emulação aplica `tc` aos pares de IPs da bridge interna, nas duas direções válidas do contrato. Para Edge–Origin e Cliente–Origin, a fronteira tratada é a **perna local entre o consumidor desse trecho e o gateway**. No sentido reverso, a fila é a saída do gateway de volta àquele par. O TCP/TLS entre gateway e VPS conserva a latência WAN natural. O efeito acrescentado sobre o HLS é observável no trecho local e a recuperação de perda nessa perna pertence à conexão TCP local. A configuração não permite afirmar que o TCP WAN sofreu a própria perda ou limitação de banda. O tratamento direto só se aplica ao URL loopback servido pelo gateway.

Cada janela admite 48 tentativas GET/HEAD em 12 minutos, 120 MiB contabilizados de modo conservador, uma conexão WAN, intervalo mínimo de dois segundos, quatro segundos de timeout de rede por tentativa e zero retries automáticos. Catálogo, corpus, warm-up, player e MISS compartilham o mesmo contador persistente. Respostas locais e HITs que não saem do Edge não gastam tentativas WAN. Em falha, o gateway conserva a reserva de bytes e interrompe novas admissões ao receber 429 ou acumular dois erros consecutivos. Reiniciar o processo não devolve o orçamento. O teste HTTP da 05.4 obedece ao envelope moderado. Uma rodada no Chrome ou ensaio com múltiplos clientes requer autorização adicional.

A espera do limitador afeta as amostras. Use estes ensaios para confirmar conectividade, cache e restauração. As comparações quantitativas históricas da 04.7, 04.7-WAN e 05.3 têm protocolo e população próprios.

## Instrumentação

`portal/static/session.mjs` combina sinal HLS de esgotamento com ausência de avanço de quadros por pelo menos 300 ms. Uma espera corroborada pode contar mesmo se o buffer ainda reporta uma fração de segundo. O detector conserva as exclusões de startup, pausa voluntária e seek. `portal/static/network.mjs` repete a consulta de Resource Timing após o callback do carregador. Amostras que continuam sem informação suficiente permanecem inconclusivas.

**Para a defesa.** Um HIT elimina a consulta Edge–gateway para aquele objeto. O caminho Cliente–Edge continua necessário. Um SHA-256 idêntico confirma os bytes no recorte verificado. A relação entre cache e economia no Origin inteiro exige atribuição confiável das requisições do servidor.

## Validação

O ensaio WAN comprovou os quatro cenários via HTTP. A reprodução real WAN, a matriz de enlaces do perfil WAN e a nova observação de interrupções continuam pendentes. As zonas de cache permanecem independentes. A [matriz de validação](validation.md#fase-054--operação-integrada-com-a-vps) contém os resultados e o alcance. A Fase 06 foi dispensada e a 07 exige autorização.

### Proposta única de validação complementar

Uma janela de até 15 minutos, 72 GET/HEAD e 240 MiB contabilizados, sem retries, com uma conexão WAN e no mínimo 2 s de intervalo. A proposta inclui reproduções Chrome curtas e sequenciais pelo caminho direto, Edge 01, Edge 02 e seleção automática, com uma publicação adaptativa se disponível. Inclui dois consumidores virtuais locais simultâneos em um único piloto, ainda em série no gateway, e tratamentos breves em enlaces não confirmados. Encerrar em 429, dois erros consecutivos, extrapolação da duração ou perda de isolamento. O executor precisará de um perfil separado, autorizado e aplicado localmente para usar esse envelope. O teste independe de mudança na VPS.
