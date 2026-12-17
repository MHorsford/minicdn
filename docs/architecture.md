# Arquitetura da Mini-CDN

## Exploração visual no portal

Abra **Arquitetura** no cabeçalho do portal ou entre em `http://127.0.0.1:8090/#arquitetura` em uma instalação já iniciada. Para consultar a mesma documentação com a plataforma desligada, abra [architecture-preview.html](../portal/static/architecture-preview.html) diretamente no navegador a partir do checkout.

Os 14 capítulos e 47 visualizações avançam do Origin remoto até a implantação completa. O índice, o conteúdo e o inspetor usam os mesmos arquivos na aba e na prévia estática. Em telas amplas, o inspetor acompanha o diagrama na lateral. A vista **Sistema inteiro** reúne entrega, publicação e controle no capítulo **Implantação completa**. Selecione caixas e setas para ver responsabilidades, protocolos e arquivos, use **Anterior** e **Próximo** para percorrer as sequências e **Ampliar** para explorar desenhos maiores. **Exportar SVG** baixa a visualização corrente. Os exemplos de ABR e de playlists são didáticos. Os controles da documentação não executam operações sobre a CDN.

## Integração operacional 05.4

O portal, os Edges e o Runner ficam no computador do operador. Na reprodução comum, os Edges e o cliente sem Edge acessam o Origin por HTTPS direto. O gateway contabiliza a demanda experimental e distingue os clientes rápidos. O [gateway de apresentação](../public/README.md) recebe conexões do público e tem uma função distinta. O Media Manager permanece na VPS. A fixture com Media Manager local continua disponível como ambiente de desenvolvimento, teste e contingência explícita. [Arquitetura e fronteiras do perfil WAN](wan-integration.md)

## Componentes

~~~mermaid
flowchart LR
    U["Navegador"] -->|"HTTP Basic + multipart / JSON"| M["FastAPI · Media Manager"]
    M -->|"tarefas e estados"| D[("SQLite privado")]
    M -->|"arquivo local"| F["ffprobe + FFmpeg"]
    F -->|"grava HLS"| S[("staging privado")]
    S -->|"rename atômico"| P[("public/videos")]
    P -->|"somente leitura"| O["Nginx · Origin"]
    U -->|"HTTP GET/HEAD · HLS"| O
~~~

## Implantação local

~~~mermaid
flowchart TB
    B["Navegador Windows ou Debian"]
    subgraph Host["Docker Desktop integrado ao Debian WSL2"]
        L1["Loopback :8083"] --> M["Manager :8000 · UID 10001"]
        L2["Loopback :8080"] --> O["Origin :80 · workers nginx"]
        M ---|"RW"| V[("volume media")]
        O ---|"RO"| V
        M ---|"RW"| D[("volume catalog")]
    end
    B --> L1
    B --> L2
~~~

Os dois serviços participam da bridge do projeto Compose. Os nomes `origin` e `media-manager` pertencem ao DNS dessa rede. `ORIGIN_URL` é a URL resolvível pelo navegador e usada no catálogo. Nos testes internos, `http://origin` verifica o mesmo servidor na porta interna. As portas publicadas são parametrizáveis e começam em loopback. Os volumes nomeados persistem além da vida dos contêineres.

| Fronteira | Política |
|---|---|
| Navegador → Manager | HTTP local para Basic Auth, HTML/JS e API JSON. POST multipart e DELETE exigem credenciais e cabeçalho de ação. O Manager verifica a origem em requisições de navegador com cabeçalho `Origin`. |
| Navegador → Origin | HTTP para GET e HEAD de HLS. Cabeçalho CORS somente para `MANAGER_URL`. A leitura de URLs HLS é pública para clientes capazes de alcançar o Origin. |
| Manager → volumes | SQLite e upload bruto em `/state` exclusivo. Staging e publicação no volume `media`. Identificadores produzidos pelo servidor e FFmpeg com entrada local. |
| Origin → volume | Montagem somente leitura. O HTTP corresponde exclusivamente aos nomes autorizados em `/media/public/videos`. |
| Ambiente remoto | O proxy termina HTTPS. O Media Manager exige autenticação administrativa. A [implantação na VPS](deployment-vps.md) descreve os nomes públicos, CORS e TLS. |

## Upload, processamento e publicação

~~~mermaid
sequenceDiagram
    participant A as Administrador
    participant M as FastAPI
    participant D as SQLite
    participant F as FFmpeg e ffprobe
    participant V as Volume media
    A->>M: POST multipart autenticado
    M->>D: reserva recebido
    M->>M: grava streaming em volume privado
    M->>D: atualiza aguardando
    M-->>A: 202 com ID
    D-->>M: trabalhador obtém tarefa e marca processando
    M->>F: inspeciona e converte MP4
    F->>V: grava HLS em staging
    F-->>M: tempo de saída
    M->>D: persiste metadados e intenção publicando
    M->>V: valida e renomeia diretório inteiro
    M->>D: marca publicado
    A->>M: GET do catálogo
    M-->>A: estado e URL HLS
~~~

## Requisição HTTP

~~~mermaid
sequenceDiagram
    participant B as Player
    participant N as Nginx Origin
    participant V as Volume publicado
    B->>N: GET /videos/id/versao/index.m3u8
    N->>V: lê manifesto
    N-->>B: 200 + MIME HLS + ETag + Cache-Control
    B->>N: GET /videos/id/versao/segment00000.ts
    N->>V: lê segmento
    N-->>B: 200 + bytes MPEG-TS
    Note over N: Log JSON por requisição de mídia
~~~

O player resolve os nomes relativos do manifesto contra a URL do próprio manifesto. O Nginx pode devolver 206 para um intervalo de bytes, 304 em uma revalidação e 404 para objeto ausente. O cache é responsabilidade dos clientes que respeitam `Cache-Control`. A distribuição mede objetos HTTP completos ou parciais conforme o método e o status.

## Disponibilidade da entrega

O Origin monta o mesmo volume em leitura, sem pré-condição de saúde do Manager no Compose. Em volume vazio, `/healthz` responde e objetos ainda ausentes retornam 404. Com mídia publicada, o Origin lê a versão mesmo com a API parada. O perfil de acesso HTTPS é preparado para validação na Fase 02. A [implementação de robustez](robustness-implementation.md) explica as fronteiras de escrita, leitura e restauração.

## Implantação na VPS

~~~mermaid
flowchart LR
  A[Operador] -->|HTTPS 443, Basic Auth| P[Nginx do Debian, TLS e limites do Admin]
  A -. administração da VPS via SSH 22 .-> S[sshd na VPS]
  B[Player externo] -->|HTTPS 443, HLS| P
  P -->|127.0.0.1:8083| M[Media Manager em Docker]
  P -->|127.0.0.1:8080| O[Origin em Docker]
  M --> D[(SQLite privado)]
  M -->|publicação| H[(Volume HLS)]
  H -->|somente leitura| O
~~~

O Admin é acessível por HTTPS. O proxy do host aplica limites e encaminha pelo loopback ao Manager, que autentica o painel e as operações. O Origin recebe requisições públicas sem cache de proxy. O Nginx do host mantém ACME em HTTP e redireciona as demais rotas para HTTPS. O catálogo e a área de trabalho permanecem fora da árvore servida. O acesso do player ao Origin atravessa dois nomes DNS, com CORS limitado ao hostname do Admin. [Manual de implantação](deployment-vps.md) · [Segurança](security.md)

## Edges locais - Fase 03

~~~mermaid
flowchart LR
    A[Cliente local] -->|HTTP 8081| E1[Edge 01]
    A -->|HTTP 8082| E2[Edge 02]
    E1 --- V1[(Volume cache 01)]
    E2 --- V2[(Volume cache 02)]
    E1 -->|GET/HEAD em HTTPS| O[Origin remoto]
    E2 -->|GET/HEAD em HTTPS| O
    A -. referência direta .-> O
~~~

Cada Edge é um Nginx separado com volume próprio e rede Compose dos Edges. O Media Manager publica no Origin e fica fora do caminho de distribuição. A mesma configuração admite um Origin local de teste, por HTTP ou HTTPS. Os dois Edges compartilham a máquina física. [Configuração, estados e sequência](edges.md)

## Catálogo público - 04.1

O proxy do host encaminha exclusivamente os GETs de lista e detalhe públicos ao Manager. Mídia HLS permanece no Origin de leitura. CORS da API se aplica no proxy, CORS de mídia no Origin e nos Edges. A ausência do Manager deixa o catálogo indisponível e a leitura de arquivos publicados continua. [Fluxo e fronteiras](public-catalog.md)

## Sequência de publicação ABR

~~~mermaid
sequenceDiagram
    participant Admin
    participant Manager
    participant FFmpeg
    participant SQLite
    participant Volume
    participant Origin
    participant Edge
    Admin->>Manager: MP4, modalidade, perfil máximo e duração alvo
    loop Representações elegíveis, uma por vez
        Manager->>FFmpeg: Codificar e muxar HLS VOD
        FFmpeg-->>Volume: Variante em staging
        Manager->>Volume: Conferir PTS, raster e codecs
    end
    Manager->>Volume: Escrever master em staging
    Manager->>SQLite: Registrar intenção publicando e metadados
    Manager->>Volume: Renomear a árvore para a pasta pública
    Manager->>SQLite: Confirmar publicado
    Edge->>Origin: GET master ou objeto de uma variante no MISS
    Origin-->>Edge: Bytes do volume somente leitura
~~~

O caminho fixo conserva `index.m3u8` direto na raiz da versão. O ABR usa `master.m3u8` e um subdiretório por representação. O SQLite descreve a mídia lógica e o volume armazena todos os objetos. O Origin e os Edges não consultam SQLite para respostas HLS. O proxy externo consulta o Manager exclusivamente para o catálogo público. [Contrato e segurança do catálogo](public-catalog.md)

## Portal local da 04.3

~~~mermaid
flowchart LR
    P[Portal FastAPI em 127.0.0.1:8090] -->|HTML, JS, CSS, configuração pública| B[Navegador HLS.js]
    B -->|GET da lista paginada| C[Proxy público de catálogo]
    B -->|GET HLS seleção manual| O[Origin]
    B -->|GET HLS seleção manual| E1[Edge 01]
    B -->|GET HLS seleção manual| E2[Edge 02]
    E1 -->|MISS ou revalidação| O
    E2 -->|MISS ou revalidação| O
    B -->|JSON| A[Arquivo experimental]
~~~

No perfil da 04.3, o portal expõe ativos, configuração pública e saúde. O contêiner usa a bridge padrão para servir o loopback. O navegador usa CORS e a política de destinos da página para atravessar a fronteira entre portal e fontes. HLS e catálogo seguem pelo plano de dados existente. Os dados de sessão ficam no navegador até a exportação. A 04.5 habilita Infraestrutura CDN no overlay local descrito abaixo. [Guia do portal](portal.md)

## Plano de carga local da 04.4

~~~mermaid
flowchart LR
    OP[CLI ou API no loopback do gerador] --> E[Motor assíncrono]
    E --> P[Preparação: catálogo VOD e playlists]
    P --> T[Trace, grupos e calendário monotônico]
    T --> C[Tarefas de consumidores]
    C --> O[Origin Nginx de laboratório]
    C --> E1[Edge 01 de laboratório]
    C --> E2[Edge 02 de laboratório]
    E1 --> O
    E2 --> O
    C --> R[CSV, JSON e resumo em volume]
~~~

Os cinco serviços formam uma bridge Docker interna com endereços fixados. Os Edges de teste montam caches separados e usam o upstream local. O gerador não publica portas e a API só atende ao loopback dentro do contêiner. A CLI usa o mesmo contrato de cenário e validação. O relatório do cliente pode ser reconciliado com o Nginx por IDs HTTP. [Gerador e operação](loadgen.md)

## Plano de controle local da 04.5

~~~mermaid
flowchart LR
    Browser[Navegador no host] -->|TCP loopback| Ingress[Entrada com destinos fixos]
    Ingress -->|8090| C[Portal FastAPI e Controller]
    Ingress -->|47181 ou 47182| E[Edge Nginx selecionado]
    G[Gerador] -->|decisão / heartbeat| C
    G -->|GET HLS direto| E
    C -->|sondas e status privado| E
    E -->|MISS ou diagnóstico| O[Origin local]
    E --> L[Log JSON por Edge]
    L -->|volume RO| C
~~~

O overlay preserva a bridge interna da 04.4 e limita o ingresso a uma bridge dedicada com cinco portas de loopback. A entrada TCP encaminha cada porta a um destino fixo e serve somente o perfil local. A API atribui a rota e registra sessões e métricas. A configuração do Nginx mantém HLS, cache e catálogo independentes. [Manual](controller.md)

## 04.6 - Orquestração do laboratório isolado

~~~mermaid
flowchart LR
    Browser[Portal no navegador] -->|JSON local| API[FastAPI e Controller]
    CLI[CLI no Debian] --> Inbox[(Fila de comandos do workspace)]
    API --> Inbox
    Inbox --> Runner[Experiment Runner no Debian]
    Runner -->|Docker local e operações fixas| Stack[Projeto de experimento]
    Runner -->|Ponte stdio| Load[API loopback do gerador]
    Browser -->|GET HLS| Edges[Origin e Edges]
    Load -->|GET HLS| Edges
    Runner --> History[(Histórico e evidências)]
    History -->|Leitura do portal| API
~~~

O Runner valida projeto, endereços e portas antes de permitir demanda. Origin e Edges vivem na bridge interna. O overlay monta uma área de trabalho separada e permite que a interface reinicie somente sua visão de estado. Dados persistentes ficam em arquivos exportáveis, com troca de cache por zona sem recriar o plano de dados. [Manual do laboratório](experiment-lab.md)

## 04.6.1 - Conexões Edge → Origin

O plano de dados de mídia mantém um grupo upstream por Edge com DNS dinâmico e pool de conexões ociosas por worker. O Host e o SNI representam o Origin configurado. As sondas permanecem independentes dos objetos de demanda. A repetição de uma conexão ao Origin economiza novos handshakes nos MISS subsequentes. O plano de controle continua atribuindo sessões e o navegador abre suas requisições diretamente na fonte escolhida. [Configuração e diagnóstico](performance-stability.md)

## 04.7 - Blocos de medição

O executor de campanha é uma CLI do operador sobre a fila tipada do Runner já existente. Geração HTTP e sessões reais do Chrome são blocos sucessivos. O plano de controle conserva reservas e seleção. O cliente continua entregando cada GET diretamente ao Origin ou Edge escolhido. A análise lê exportações sanitizadas offline. [Protocolo experimental](benchmark-protocol.md)

## 04.7-WAN - Fronteiras de cache

O modo de reprodução pertence ao cliente. Em Experimental, o navegador atravessa seu cache HTTP e chega ao Edge. O Edge preserva sua decisão de armazenamento compartilhado e entrega a mídia diretamente pelo plano de dados. No Origin direto, fetch com `no-store` mantém o controle de cache no cliente. A confirmação de capacidade usa uma rota local fora dos objetos HLS. [Política e observações](wan-validation.md)


## 05.1 - Emulação por enlace no laboratório

A bridge interna da 04.5 recebe filtros por destino nas interfaces dos endpoints selecionados. Cada sentido tem uma fila de saída. Os processos do Origin, dos Edges, do gerador e do plano de controle seguem as mesmas rotas. A entrada TCP existente para o navegador preserva as portas de loopback. O portal e os serviços de mídia permanecem sem NET_ADMIN. Auxiliares locais compartilham apenas os namespaces correspondentes e são controlados por uma CLI do operador. [Topologia, segurança e calibração](network-emulation.md)


## 05.2 - Agenda de rede no plano de controle

```mermaid
sequenceDiagram
    participant P as Portal ou CLI
    participant R as Runner do workspace
    participant N as Auxiliares NetEm
    participant E as Gerador e tráfego HLS
    P->>R: Cenário v2 no spool
    R->>R: Preflight e aquecimento em baseline
    R->>N: Perfil inicial
    N-->>R: Filtros e filas confirmados
    R->>E: Libera demanda
    R->>N: Restaura e aplica transições sequenciais
    E-->>R: Telemetria HTTP e de reprodução
    R->>N: Restaura baseline
```

Os auxiliares ficam nos namespaces do mesmo projeto Docker. O Controller observa tráfego real pelas rotas da 04.5. O portal conserva acesso restrito ao spool e a dados de observação. [Contrato e ciclo de vida](network-integration.md)


## Isolamento da campanha 05.3

O supervisor local usa o spool já existente do Runner. Cada rodada separa aquecimento e aplicação de rede. Origin e Edges produzem logs de entrega. O Chrome usa o ingresso TCP local, exporta métricas da reprodução e associa requisições CDP a logs Nginx. CSVs consolidados são derivados dos arquivos brutos após o encerramento. [Topologia e fluxos](network-campaign.md)

## Base visual do portal MiniCDN 2.0

O cabeçalho fica no documento servido pelo portal. Seus links usam fragmentos do próprio documento e selecionam áreas existentes em `navigate()`. Laboratório e Clientes usam o painel montado pelo `lab.mjs`. O portal e a prévia estática de Arquitetura compartilham os tokens de `portal.css`. Os fluxos de publicação, controle e entrega descritos nos diagramas continuam com os mesmos serviços e contratos. [Correspondência de telas](interface.md)

## Biblioteca e início da sessão

A biblioteca recebe o snapshot validado já obtido pelo portal e projeta publicação, duração e qualidades no navegador. A separação visual utiliza o fragmento `#reproducao`, com o mesmo documento e o mesmo elemento de vídeo. A identidade do objeto e a seleção da fonte continuam sendo verificadas no início explícito da sessão. A biblioteca evita dependência de novos serviços e preserva as fronteiras entre catálogo, controle e mídia. [Contrato do catálogo](public-catalog.md) · [Fluxo da Etapa 2](interface.md#fluxo-e-defesa)

## Superfície do player e sessão HLS

`player-workspace` contém o vídeo permanente, a barra e o painel técnico. A Fullscreen API amplia esse elemento onde suportada. `portal.mjs` continua gerenciando sessões, loader, HLS, Controller e Runner. `player.mjs` recebe o estado de seleção e sessão e usa eventos HTMLMediaElement para apresentar o transporte. A abertura de painéis, a alteração de tamanho e o recolhimento da barra são ações locais da interface. [Levantamento do player](interface.md#levantamento-e-matriz-suplementar) · [Fullscreen API](https://developer.mozilla.org/en-US/docs/Web/API/Fullscreen_API)

## Palco audiovisual da Etapa 3.1

`#player-screen` dimensiona o vídeo. A barra e `#player-dock` são camadas absolutas no mesmo palco. `#player-workspace` é a raiz de tela cheia e agrupa o quadro e suas ferramentas. A troca entre painéis mantém a geometria e os nós usados pelo HLS, Controller, Runner e telemetria. [Relatório da correção visual](interface.md#etapa-31---fidelidade-visual-e-experiência-cinematográfica)

## Janelas compartilhadas de telemetria e intervenção

As duas janelas são filhas de `#player-dock` em `#player-workspace`. O estágio visual mede o vídeo e oferece aos painéis um limite de posição. `floating-panels.mjs` acompanha o tamanho desse limite. A vista de telemetria lê os nós atualizados pela sessão, enquanto o seletor de intervenção emite `minicdn:quick-command` para o consumidor já conectado em `lab.mjs`. [Relatórios das Etapas 4 e 5](interface.md#etapa-4---estatísticas-para-nerds)

## Camadas da experiência de streaming

O cabeçalho e a vitrine compartilham cores e espaçamento. A vitrine usa a janela como referência e as demais áreas mantêm o contêiner técnico. A configuração e a telemetria continuam como camadas de `#player-dock`. O mesmo `#video` dimensiona a superfície audiovisual em janela e tela cheia. [Projeção visual e invariância](interface.md#matriz-suplementar-da-etapa-51)

## Rotas técnicas e formulário compartilhado

As vistas `#laboratorio` e `#clientes` são destinos de navegação, com os mesmos nós movidos entre a área principal e `#advanced-drawer` quando necessário. O roteamento do portal determina visibilidade e foco. `refreshLab()` responde a mudanças de hash e alimenta os mesmos consumidores com dados do Runner. A navegação não cria nenhum componente de execução adicional. [Matriz de vínculos](interface.md#matriz-suplementar-dos-ambientes-técnicos)

## Clientes virtuais e origens da observação

O Laboratório fornece o rascunho à vista Clientes e o Runner disponibiliza os snapshots por meio da API do portal. O Controller decide rotas automáticas no fluxo do gerador. A aba lê esses destinos entre os consumidores ativos, os destinos das tentativas HTTP e a identificação em respostas recentes como evidências distintas. As operações do grupo usam o mesmo canal de comandos e recibos do Runner. A mesma região Clientes é apresentada na rota técnica ou em Avançado, nas condições da Etapa 6.1. [Matriz de correspondência](interface.md#etapa-62---clientes-virtuais-e-distribuição-de-carga)

## Topologia operacional na interface

A vista **Infraestrutura** separa a entrega de conteúdo do plano de controle. O caminho principal passa do Origin na VPS aos Edges e aos consumidores. O acesso direto ao Origin é possível quando habilitado. O Controller decide a seleção, e o Runner coordena o gerador e os ensaios. O desenho representa a arquitetura, enquanto os badges e o histórico se referem a observações fornecidas pelos serviços. [Fontes e limites](interface.md#complemento-à-matriz-funcional)
