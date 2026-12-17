# Decisões de arquitetura

## ADR 01 - Aplicação e entrega em dois serviços

**Contexto.** A equipe precisa publicar por navegador e medir acessos a arquivos HLS do Origin.

**Alternativas.** Servir arquivos pelo FastAPI ou manter uma origem estática separada.

**Decisão.** Usar FastAPI para escrita e catálogo e Nginx para a entrega estática, com volume compartilhado somente para leitura no Origin.

**Consequências.** A entrega e os logs de mídia são independentes da API. Um volume comum aproxima os serviços na implantação desta fase.

## ADR 02 - SQLite e trabalhador único

**Contexto.** A primeira versão tem um painel administrativo e uma VPS planejada de 1 vCPU.

**Alternativas.** Banco e fila externos, ou SQLite e uma thread de despacho.

**Decisão.** Uma instância Uvicorn, SQLite WAL e uma conversão por vez. A fila faz reserva transacional. A Fase 01.1 preservou o escritor único e substituiu WAL por rollback journal com lock no volume. [Decisões e ensaios da Fase 01.1](robustness-implementation.md)

**Consequências.** A operação é pequena e reproduzível. Escalonar para mais instâncias do Manager exigiria um protocolo de posse e recuperação diferente.

## ADR 03 - Uma rendição por mídia em HLS VOD

**Contexto.** O experimento precisa de objetos estáveis e conteúdo comparável.

**Alternativas.** Multirrepresentação adaptativa, MP4 progressivo ou HLS VOD com uma qualidade.

**Decisão.** Codificar MP4 para H.264 e AAC opcional, segmentar MPEG-TS e usar um manifesto VOD versionado. Publicar o diretório por rename após validação.

**Consequências.** IDs estáveis permitem validar bytes e cache HTTP. O player recebe uma única qualidade. O tamanho dos segmentos depende do conteúdo, do controle de taxa e da duração real.

## ADR 04 - Autenticação Basic e player com acesso direto

**Contexto.** O painel administra uploads e o player deve revelar o tráfego real do Origin.

**Alternativas.** Sessão por cookie, autenticação Basic ou proxy de mídia no painel.

**Decisão.** Usar Basic Auth no Manager em loopback, validar escritas com cabeçalho próprio e origin do navegador, e permitir CORS do Origin para o endereço configurado do painel. Usar HLS nativo ou HLS.js local.

**Consequências.** O navegador envia credenciais no acesso ao painel. Para uso remoto serão necessários TLS, autorização explícita e controles operacionais de exposição. O Origin entrega leitura a clientes que chegam à porta e possuem a URL.

## ADR 05 - Backup com parada coordenada

**Contexto.** O catálogo SQLite e a mídia ocupam volumes diferentes.

**Alternativas.** Snapshot com os serviços ativos e coordenação de publicação, ou parada breve.

**Decisão.** Parar ambos os serviços, copiar o SQLite pela API de backup e empacotar as árvores. Validar SHA-256 e restaurar em volumes vazios.

**Consequências.** A cópia mantém coerência entre referências e objetos. O Origin tem uma janela de indisponibilidade durante o backup.

## ADR - Separação entre proxy TLS, Origin e painel

O operador já tinha Nginx e Certbot funcionais no Debian. Reaproveitamos o proxy do host e o webroot ACME. Um proxy adicional em Docker exigiria outra fronteira operacional. O proxy sem cache mantém o caminho direto para o Origin como referência dos experimentos. A primeira implantação exigiu túnel SSH e credencial. Em 27/11/2026, o responsável aprovou HTTPS direto com Basic Auth para facilitar o uso pela equipe e a defesa. A decisão mantém os serviços em loopback e acrescenta limites e logs no Nginx. O painel passa a receber tentativas externas e mantém uma única conta compartilhada. A configuração de acesso exclusivo por túnel foi guardada para rollback. [Implantação](deployment-vps.md)

## ADR - Dois Edge caches Nginx por demanda

Dois contêineres locais, template compartilhado, volumes independentes e política estrita por padrão. Um proxy sem cache separa o custo do salto adicional do efeito do reuso. A política resiliente é configurável para comparar disponibilidade sob falha. Range e condicionais contornam o cache, preservando o corpo integral como unidade de armazenamento. O TLS do Origin é verificado por CA e hostname. Como a autorização remota é de leitura, a correlação com logs do Origin é feita na fixture. [Fundamentos operacionais](edges.md)

## ADR - Expor catálogo por duas rotas estritas

A mesma aplicação FastAPI e a tabela SQLite de publicação fornecem o estado dos vídeos. Uma projeção SQL e modelos públicos separam a leitura do contrato administrativo. O proxy no host encaminha somente as rotas GET de catálogo. Expor esse proxy dentro do contêiner Origin adicionaria uma dependência a um serviço hoje independente. CORS usa origens explícitas e o cache do catálogo fica desligado. [Contrato e evidências](public-catalog.md)

## ADR - ABR sequencial e esquema versionado

**Contexto.** O Origin entrega uma árvore imutável e o Manager mantém catálogo e recuperação em um único processo com uma fila. O ambiente alvo tem 1 vCPU.

**Alternativas.** Codificar várias saídas ao mesmo tempo com `var_stream_map` ou em processos paralelos. Normalizar qualidades em uma tabela filha. Voltar a versão de código usando o mesmo catálogo migrado.

**Decisão.** Codificar sequencialmente e calcular o master com o resultado medido. Gravar as qualidades como JSON validado no registro do SQLite, dentro da intenção de publicação. Preservar o layout fixo e executar o retorno à versão antiga exclusivamente em volumes novos restaurados com `restore-fixed`.

**Consequências.** Conversão dura a soma dos trabalhos e a mesma mídia ocupa mais espaço. O prazo e o disco têm um orçamento compartilhado. Em rollback, dados posteriores ao snapshot ficam sob a revisão compatível e exigem reconciliação se houver nova escrita. [Guia e limitações](adaptive-hls.md)

## ADR - portal local com medição no navegador

**Contexto.** O catálogo e as mídias já são servidos pelo Origin e pelos Edges. O navegador precisa acessar os objetos e correlacionar suas respostas sem gerar BYPASS por cabeçalhos experimentais.

**Alternativas.** Proxy de mídia no backend do portal, HLS nativo e coleta pontual, ou HLS.js com loader HTTP instrumentado e apresentação de quadros observada.

**Decisão.** HLS.js fixado, backend estático separado, GET direto às origens declaradas. A classificação usa Resource Timing e cabeçalhos expostos por CORS. O cabeçalho downstream opcional separa o cache de navegador do cache interno do Edge.

**Consequências.** O portal não consome banda de retransmissão de mídia. CORS, o decoder do navegador e a exposição de cabeçalhos delimitam as medições. A qualidade automática é escolha de bitrate pelo HLS.js. A seleção manual de Edge conserva o contrato de sessão. [Método](portal.md)

## ADR - Gerador HTTP local em rede interna

**Contexto.** A equipe precisa controlar a demanda e distinguir atraso do servidor, espera pelo pool e limitação do próprio gerador. A configuração normal dos Edges aponta para produção.

**Decisão.** Usar aiohttp em contêiner próprio, uma tarefa por consumidor e um motor para CLI/API. A configuração do ensaio fixa uma rede interna, upstream local, caches separados e destinos simbólicos. A API fica no loopback do contêiner. A preparação valida os manifestos no Origin antes de congelar um plano independente de destino.

**Consequências.** O ambiente permite comparar rotas controladas e identificar as tentativas. As métricas são observações HTTP. A seleção automática e a campanha completa seguem etapas separadas. [Definições e limites](loadgen.md)

## ADR - Controller como módulo local do portal

FastAPI já atende a interface do navegador. A mesma origem evita uma API de controle com CORS aberto e permite compartilhar o ciclo de vida da observação. A alternativa de um serviço separado acrescentaria uma porta e comunicação entre processos nesta fase. A implantação independente continua possível se houver necessidade de múltiplos processos. O registro em memória, com trava única, exige um worker e recomeça após reinício.

O Docker Desktop deixou portas de contêineres exclusivamente internos sem publicação efetiva. A entrada TCP isolada fornece cinco mapeamentos fixos de loopback e mantém a bridge interna do Origin, Edges e gerador. O Controller fica fora da distribuição dos objetos. Logs passam por volumes dedicados e status por um listener privado. [Fronteiras de confiança](controller.md#contrato-e-fronteiras)

## ADR - Executor local e cache por zona

O Runner precisa administrar um projeto Docker limitado e acessível também por CLI. Montar o socket no portal daria à aplicação autoridade sobre outros contêineres. A fila local de operações tipadas permite manter a autoridade no processo iniciado explicitamente pelo operador. O mesmo daemon serve a UI e a CLI e usa travas de workspace e de execução no motor.

Para cache frio, diretórios e zonas exclusivos separam rodadas da zona comum. O Nginx valida cada configuração e recarrega no mesmo projeto. O caminho normal volta no encerramento. Essa alternativa preserva arquivos antigos e evita reiniciar a plataforma a cada condição. A comparação rejeita tráfego sem atribuição e a coleta permanece local. [Operação](experiment-lab.md)

## 04.6.1 - Pool no upstream e validade das comparações

- **Contexto.** Cada segmento em MISS abriu nova conexão TCP/TLS no baseline local. Trace idêntico também escondia topologia diferente em B em relação a C/D.
- **Decisão.** Usar grupo upstream com DNS dinâmico, SNI explícito e pequeno pool por worker. Preservar distribuição fixa em B/C/D e verificar a chave do mapeamento em comparações entre Edges. Manter failover limitado com diagnóstico dedicado no navegador.
- **Alternativas.** Fixar IP bloquearia atualização por DNS. Alterar buffering ou cache lock trataria hipóteses sem evidência específica. Incorporar destino à chave de demanda impediria comparar o baseline A com os Edges.
- **Consequências.** O HIT conserva a chave e o caminho local. A comparação Edge-Edge de históricos anteriores exige metadados de distribuição. Ganhos remotos e comportamento sob saturação exigem ensaios próprios. [Relatório](performance-stability.md)

## 04.7 - Blocos pequenos, cache e conexões independentes

- **Contexto.** O desenho de 180 s exigiria cerca de três horas de demanda ritmada apenas no núcleo. A arquitetura já mede três sinais, locks de cache, conexões e sessões.
- **Decisão.** Usar 12 s e conservar cinco repetições em A/B/C/D. Reiniciar workers do Edge depois de preparar o cache. Roteamento usa bloco R e amostra própria com versões fixas.
- **Alternativas.** Reduzir repetições diminuiria a medição de dispersão entre runs. Reutilizar a zona padrão eliminaria o controle experimental de estado. Usar o modo exploratório para roteamento permitiria mudanças de demanda durante a comparação.
- **Consequências.** A evidência trata VOD curto, duas unidades navegáveis por vídeo e efeitos de pequeno porte em rede local. Duração longa, comportamento escalável e ABR sob perturbação permanecem perguntas posteriores. [Protocolo](benchmark-protocol.md)

## 04.7-WAN - Política de cache por sessão do navegador

- **Contexto.** Respostas previamente armazenadas no modo normal podem sobreviver à troca de sessão. O Fetch com `no-store` acrescenta diretivas que o Edge anteriormente tratava como BYPASS.
- **Decisão.** Identificar o perfil por Accept CORS-safelisted e confirmar no Edge local. Normalizar somente o par exato de diretivas para a origem cadastrada e manter `no-store` na resposta downstream.
- **Alternativas.** `no-store` apenas na resposta depende de não existir uma entrada anterior. Query busters mudariam a identidade do objeto e introduziriam outro tratamento do cache interno.
- **Consequências.** O perfil se confirma por sessão e por resposta do Edge. Uma versão legada continua disponível em Normal. Os dados do servidor, a chave do cache e os controles de qualidade e roteamento mantêm seus contratos. [Relatório](wan-validation.md)


## 05.1 - Fila de saída por par de endpoints

**Contexto.** Aplicar uma fila única ao Edge misturaria a entrega aos clientes, as consultas ao Origin e as observações administrativas.

**Alternativas.** Uma bridge por enlace melhora a separação física, mas exige mais sub-redes e renumeração dos endereços dos consumidores e do Controller. Um gateway HTTP mudaria a fronteira de transporte e o comportamento TCP.

**Decisão.** Reutilizar a bridge interna dedicada com PRIO e filtros IPv4 por peer para selecionar a fila NetEm em cada direção. A entrada TCP existente também usa IP reservado na bridge. A CLI valida identidade e faz rollback por handle.

**Consequências.** Um perfil ativo por vez. Baseline em `noqueue`. Uma fila reversa de acesso pode receber tráfego de mais de uma classe de cliente. A administração conserva a primeira banda e recursos compartilhados ainda podem causar interferência. [Calibração e limites](network-emulation.md)


## 05.2 - Perfil compartilhado, intervenção e comparabilidade

O schema 1 do laboratório descrevia intenções em outra escala. O schema 2 referencia o contrato NetEm validado, e o histórico permanece legível. A agenda no Runner evita uma segunda orquestração e serializa a propriedade da fila. A presença de um perfil no plano tem significado diferente da sua confirmação e da observação HTTP. Por isso a comparação estrita exige estabilidade durante a demanda. O contraste de rede tem identificação própria. [Decisão e consequência metodológica](network-integration.md)


## ADR - Tratamento estático na comparação principal de QoE

O piloto de troca em linha preservou a topologia e reduziu as operações nas filas do mesmo enlace. O atraso acumulado no host excedeu a tolerância planejada. Mantivemos os ensaios temporais registrados como exploração e congelamos a comparação principal com 2 Mb/s. O fator comparado é a seleção da qualidade. Os perfis temporais continuam disponíveis para ensaios que registrem a cronologia efetiva. [Dados do piloto](network-campaign.md)

## 05.4 - Controle único de acesso WAN

A topologia reaproveita o alias do laboratório e adiciona um gateway local confiável para contabilizar preparação, carregamento, sonda e consulta de mídia. Autorizar saídas diretamente em cada Edge deixaria o orçamento repartido entre componentes. O gateway preserva HTTPS, isola o alcance da emulação à perna local e introduz espera administrativa que exige cautela na comparação de latências. [Implementação e limites](wan-integration.md)

## MiniCDN 2.0 - identidade visual e rotas do cabeçalho

A primeira etapa precisava de uma identidade comum para Streaming, Laboratório e Arquitetura. Criar um roteador ou montar cópias dos painéis aumentaria o risco de desconectar IDs, eventos e sessões. O cabeçalho usa os hashes existentes e os componentes compartilham variáveis CSS definidas em `portal.css`. Laboratório e Clientes continuam no painel já montado por `lab.mjs`. Assim, a apresentação pode evoluir em etapas e a prévia da Arquitetura continua disponível diretamente no checkout. [Relatório da etapa](interface.md)

## MiniCDN 2.0 - snapshot e entrada para reprodução

A vitrine precisava abrir rapidamente e manter o cenário experimental intacto. O catálogo público atual já oferece lista paginada, ID, versão, duração e variantes. A implementação usa esse snapshot, com capas CSS e detalhes locais. **Assistir agora** seleciona o item e abre os controles. A confirmação separada mantém os passos de admissão, fonte e modo, inclusive para rodadas preparadas. As alternativas de extrair frames HLS, usar imagens externas ou persistir histórico exigiriam novos efeitos fora do catálogo, por isso ficaram fora desta etapa. [Relatório](interface.md)

## MiniCDN 2.0 - transporte e painéis no mesmo contêiner

Substituir o player ou controlar a sessão pelo DOM duplicaria responsabilidades do HLS.js e da instrumentação. A superfície da Etapa 3 reutiliza o vídeo, aciona funções nativas de mídia e expõe o seletor real de qualidade e os painéis já existentes. A tela cheia do contêiner mantém ferramentas do portal visíveis em navegadores compatíveis. Quando o navegador oferece apenas tela cheia nativa do vídeo, os recursos HTML do contêiner ficam disponíveis ao voltar para a página. [Etapa 3](interface.md#etapa-3---reformulação-do-player) · [Vídeo no Safari](https://developer.apple.com/documentation/webkit/delivering-video-content-for-safari)

## Etapa 3.1 - geometria independente dos painéis

O encaixe em colunas da Etapa 3 fazia os painéis disputarem o espaço do vídeo. A correção usa o palco como referência geométrica. As áreas técnicas são sobreposições com rolagem interna. O celular usa regiões superior e inferior, deixando a imagem visível no caso de teste. A alternativa de preservar a visualização em colunas foi descartada para o player dedicado. [Comparação de geometria](interface.md#geometria-e-revisão-visual)

## Etapas 4 e 5 - janelas e navegação interna

A decisão adota cabeçalhos manipuláveis no desktop e duas folhas fixas em retrato móvel. Uma única camada posiciona os painéis sem interferir no quadro audiovisual. As estatísticas usam linhas porque rótulos e valores precisam continuar alinhados a cada amostra. Um seletor textual deixa os controles reais legíveis em uma janela estreita. O registro de solicitações existente sustenta a vista de segmentos. A vida útil da operação permanece com o executor quando a janela é minimizada ou fechada. [Critérios e capturas](interface.md#galeria-das-etapas-4-e-5)

## Etapa 5.1 - Largura da vitrine e arte de substituição

O limite do contêiner operacional criava margens excessivas em monitores amplos. A página inicial passa a ocupar a janela com margens de conteúdo proporcionais. A alternativa de replicar a largura do formulário foi descartada. O catálogo local apresenta arte abstrata quando o contrato não dispõe de capas e mantém a grade com poucas publicações. Camadas do player seguem a geometria verificada na Etapa 3.1. [Capturas comparativas](interface.md#capturas-comparativas-da-etapa-51)

## Etapas 6.0 e 6.1 - Vistas e ciclo de vida

O Laboratório e Clientes compartilham valores, callbacks e sinais do Runner. A decisão abre uma vista por hash e preserva os nós usados em Avançado e Preparar aula, movendo-os quando o contexto precisa deles. A alternativa de clonar formulários foi descartada por risco de duplicar IDs, estado e ações. A experiência de três regiões compacta a escolha de roteiros e mantém análise e intervenção próximas. [Causa e contratos](interface.md#por-que-laboratório-aparecia-em-clientes)

## Etapa 6.2 - Proveniência das contagens

**Contexto.** Meta, concorrência observada e entrega HTTP têm fontes e significados distintos. Uma topologia com ícones individuais exigiria atribuições que o Runner não publica.

**Decisão.** Usar contagens agregadas com escala comum, lista e inspeção única. Conservar os snapshots e comandos no módulo compartilhado do Laboratório. A identificação do Edge pelo cabeçalho fica com a amostra HTTP.

**Consequência.** A vista oferece comparação entre contextos e operações do grupo selecionado, nos limites do Runner. Histórico e análise de outras rodadas seguem em Resultados.

## Etapa 6 - Diagramas e evidências da apresentação

A topologia na vista operacional representa os caminhos possíveis do conteúdo. O Controller e o Runner aparecem em faixa separada para explicitar suas funções. Estado, rotas e reatribuições usam as respostas existentes. Resultados usa os dados e critérios originais e reorganiza somente sua leitura e acesso. A decisão evita coleta e processamento científico adicionais.

## Encerramento da interface - Decisões de apresentação

Avançado preserva seus controles e mantém a W2 recolhida em Preparar aula, com abertura independente. O resumo do preparo usa o snapshot que a interface já recebe. Arquitetura preserva os desenhos e o conteúdo, e muda a posição do inspetor conforme a largura para reservar espaço às visualizações. A prévia compartilha os arquivos locais da aba.
