# Operação integrada com Origin remoto - 05.4

O [portal local](http://127.0.0.1:8090) reúne Streaming, Infraestrutura CDN, Clientes virtuais, Laboratório experimental e Resultados. O Origin e o Media Manager permanecem na VPS. Confira os [endereços da infraestrutura](instalacao.md#endereços-da-infraestrutura) e configure o HTTPS do Origin em `.env.edges`, na variável `EDGE_UPSTREAM`. O portal usa a API pública e não recebe credenciais administrativas.

## Iniciar e parar

No Debian, entre na raiz do repositório com Docker Desktop disponível. Para aplicar esta atualização sobre uma execução anterior, faça a parada antes da nova inicialização.

~~~bash
./stop.sh
./start.sh
~~~

Os atalhos estão versionados e chamam `scripts/platform.sh`. O [manual do integrante](instalacao.md#4-primeira-execução) reúne a instalação, os endpoints de prontidão e o diagnóstico de inicialização.

Se o Docker Desktop apontar um erro de montagem de `/etc/nginx/lab-edge/probe.conf` depois de reiniciar uma instalação anterior, atualize a revisão e execute `./start.sh`. O Compose recria os Edges para usar o diretório de configuração e o Nginx gera `probe.conf` dentro de cada contêiner. Os volumes ficam no mesmo projeto.

O workspace padrão é `~/.local/state/minicdn/platform-wan`. `./stop.sh` cancela o Runner, espera a retirada das filas e encerra o projeto local, preservando mídia, caches, volumes e resultados. A fixture com Origin local tem procedimento explícito no [manual do laboratório](experiment-lab.md).

## Caminhos de entrega

~~~mermaid
flowchart LR
  B["Navegador"] -->|"Catálogo e acesso direto · HTTPS"| V["Origin na VPS"]
  B --> E["Edge 01 ou Edge 02 · cache independente"]
  E -->|"Uso normal · HTTPS persistente"| V
  X["Runner, gerador e sessão experimental"] --> EE["Mesmos Edges em bridge interna"]
  X --> G["Gateway local com orçamento"]
  EE --> G
  G -->|"Somente no ensaio · HTTPS"| V
~~~

Na utilização normal, o navegador consulta o catálogo ao abrir e atualizar o portal. O acesso direto pede os objetos HLS ao Origin real. Os Edges usam HTTPS com SNI e verificação de certificado. No perfil rápido autorizado, o endereço do upstream pode ser fixado em vez de resolvido dinamicamente. Uma URL canônica conserva a chave `upstream|URI`; as zonas experimentais ficam separadas e os caches existentes são preservados. O Controller lê snapshots curtos de saúde e catálogo nos Edges. Uma sonda de saúde e o log de uma entrega HLS são observações distintas.

O seletor **Experimental** do player controla o cache HTTP do navegador. Ele pode ser usado no perfil normal e mantém o cache interno dos Edges. Um ensaio científico é iniciado no **Laboratório**, com autorização da sua janela. O Runner recria somente os dois Edges no início e no fim de um ensaio WAN. Assim encerra conexões dos workers anteriores e retira a interface externa antes de emitir demanda. A interface reporta o estado de preparação. As requisições do player vinculadas ao ensaio são marcadas com um tipo `Accept` compatível com CORS. Um Edge já restaurado responde HTTP 409 a essa marca antes de consultar a VPS. A marca não participa da chave de cache.

| Aspecto | Uso normal | Experimento WAN |
|---|---|---|
| Catálogo | HTTPS direto pelo navegador | Snapshot e consultas de preparação contabilizadas |
| Media via Edge | HTTPS direto do Nginx à VPS | Gateway com saída única e contabilizada |
| Media sem Edge | HTTPS direto do navegador à VPS | Gateway local sem cache Edge |
| Limites | Timeouts, cotas Docker, acesso local e rotas GET/HEAD restritas | Cota autorizada por janela. Padrão de 12 min, 48 tentativas e 120 MiB. Uma conexão WAN, 2 s de espaçamento e zero retries |
| NetEm | Baseline | Perfis locais explicitamente solicitados |

Em D, R e no roteiro ABR, o Runner espera a conclusão da última admissão após o aquecimento e bloqueia consultas HTTPS durante a demanda. O gateway fecha a conexão de preparação e rejeita qualquer novo acesso que precisaria seguir à VPS. As zonas aquecidas permanecem no Nginx. Compare `wan-demand-start.json` com `wan.json`. Em A/B/C, os logs separam espera administrativa de tempo HTTPS até os cabeçalhos. [Roteiros e cotas](experiment-lab.md#roteiros-guiados-no-portal-integrado)

Na WAN emulada, o sentido reverso Edge-Origin atua na fila local de saída do gateway para o Edge. Os caminhos cliente-Edge e cliente-gateway usam os IPs da bridge interna. O HTTPS gateway-VPS mantém as condições naturais da Internet. Perda e retransmissão em uma conexão TCP local não medem a perda do trecho WAN. O Runner verifica propriedade, endereços e namespaces antes de aplicar e restaurar. As configurações e contadores ficam nos resultados de cada execução.

## Clientes rápidos durante a reprodução

1. Dê play em Streaming e confira **Servidor conectado** no painel de métricas.
2. Abra **Clientes virtuais** e pressione **+**. Os consumidores usam a publicação selecionada, com qualidade fixa no gerador. Escolha o mesmo Edge do player para demonstrar banda compartilhada ou **Automático** para comparar decisões do Controller.
3. Em **Largura de banda**, escolha **Entrega do player atual**, aplique um limite e acompanhe separadamente a QoE do vídeo e as respostas HTTP dos virtuais. Abra **Infraestrutura CDN** para ver a distribuição efetiva e o enlace compartilhado.
4. Use **−** para cancelar um consumidor ou **Restaurar** no painel de clientes para encerrar todos. Use **Restaurar tudo** para também retirar o tratamento de rede.

O gerador e o ingresso do navegador estão na mesma classe da fila de saída do Edge para os consumidores. A cota é agregada nesse enlace. Consumidores direcionados ao outro Edge e o player em Origin direto ficam fora dessa fila. O cache do Nginx continua compartilhado entre o player e os virtuais no mesmo Edge. MISS, HIT e revalidação surgem do tráfego real. O grupo rápido abre sua admissão automaticamente e guarda a telemetria no workspace, em `quick-runs/`.

Requisições do gerador são identificadas pelo IP verificado da bridge. Em caso de MISS, somente elas seguem para o gateway com cota. O player mantém o upstream HTTPS direto e o catálogo permanece acessível. O cache lock ainda pode fazer consumidores do mesmo objeto aguardar um preenchimento já em curso. Os logs do gateway separam a espera de admissão do tempo HTTPS. No caminho rápido, o gateway limita a quatro as admissões simultâneas em processamento. No gerador, apenas HTTP 503 admite nova tentativa, sujeita ao limite configurado. Um limite encerra novas consultas admitidas e não limpa o cache. Redimensionar o grupo não renova a janela.

| Variável ao executar `./start.sh` | Padrão | Faixa |
|---|---:|---:|
| `MINICDN_QUICK_WAN_CLIENTS` | 4 virtuais | 1-8 |
| `MINICDN_QUICK_WAN_ATTEMPTS` | 120 tentativas na janela | 1-120 |
| `MINICDN_QUICK_WAN_MIB` | 96 MiB na janela | 1-120 |
| `MINICDN_QUICK_WAN_WINDOW_S` | 720 s | 60-720 |
| `MINICDN_QUICK_WAN_DURATION_S` | 120 s de demanda do grupo | 10-120 |

O limite da sessão rápida cabe no orçamento já vigente. A saída WAN contabilizada fecha quando a sessão encerra, expira ou se recupera de uma interrupção. No caso de conflito de rotas ou cotas, encerre a sessão ativa primeiro. Os controles científicos continuam em Avançado.

## Reatribuição e telemetria

A [reavaliação adaptativa](controller.md#reavaliação-durante-a-reprodução) considera latência e carga mesmo com os dois Edges saudáveis. A recuperação por falha segue critérios próprios.

Em sessões automáticas, o Controller aceita como evidência de falha um HTTP 502/503/504 recente no log do Edge atual, desde que o `X-Request-ID` e a publicação coincidam. Sondas e políticas existentes continuam válidas. O player preserva a posição na tentativa de retomada e registra a decisão ou a causa da recusa. Rotas manuais continuam explícitas.

O player mantém a medição de espera corroborada por eventos do HLS.js e avanço da posição. Goodput do corpo fica indisponível quando o navegador leu o corpo inteiro de uma vez ou a duração útil foi inferior a 2 ms. O tempo total e o tamanho continuam disponíveis. A estimativa interna de banda do HLS.js conserva seu funcionamento anterior.

[Incidente, validação e pendências](validation.md#correção-da-regressão-da-fase-054)
