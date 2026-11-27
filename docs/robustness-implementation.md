# Robustez e confiabilidade do Origin — Fase 01.1

O Media Manager continua recebendo e publicando. O Nginx entrega arquivos HLS. Os [procedimentos de validação](validation.md) e a matriz abaixo registram os testes locais das fases 01 e 01.1.

## Consistência, atomicidade e idempotência

O SQLite guarda intenção, estado, ID, versão e metadados. O volume de mídia guarda staging e as versões HLS. Cada repositório tem uma fronteira própria. No mesmo filesystem, o rename muda de uma vez o caminho visível aos leitores. Uma transação SQLite muda as linhas do catálogo em conjunto. O código coordena essas duas operações sem uma transação distribuída.

| Janela | Estado durável | Ação no retorno |
|---|---|---|
| Upload interrompido | `recebido` e, possivelmente, arquivo parcial | `Jobs.abandon` preserva o arquivo recuperável em `/state/uploads/quarantine` e marca falha. O cliente pode reenviar o original. |
| Conversão interrompida antes da intenção | `processando` | Uma publicação legada completa com metadados pode ser vinculada. Nos demais casos, staging e original vão para quarentena e o trabalho termina em falha. |
| HLS validado, antes de publicar | `publicando` e HLS em staging | `Jobs.finish_publication` verifica a versão estruturalmente e renomeia o diretório para o destino. |
| Rename concluído, SQL ainda pendente | `publicando` e HLS no destino | `Jobs.finish_publication` usa o destino já existente e conclui o catálogo. `retry_transitions` trata a intenção mesmo com o Manager em execução. |
| Exclusão pedida, pasta pública ainda existe | `removendo` | `Jobs.finish_delete` retira o diretório para staging, sob a intenção durável de exclusão, e conclui a limpeza. |
| Exclusão após retirada ou limpeza | `removendo` e diretório privado ou ausente | A mesma rotina conclui o que resta e remove a linha. Há 204 para conclusão e 404 para uma nova consulta após a retirada. |
| Registro ou versão sem par | Nenhuma intenção que justifique a exposição | `Jobs.recover` e `quarantine_orphans` retiram o órfão e preservam bytes. O scan busca nomes compatíveis com o layout da aplicação. A lista de referências devolvida por `inspect_hls` identifica segmentos excedentes dentro de uma versão válida. `Jobs.inspect_version` preserva esses arquivos em quarentena sem mexer nos segmentos da playlist. |

`Jobs.process` registra `publicando` só depois da conversão e validação. A conclusão não reescreve metadados de uma publicação válida se os valores já são iguais. A segunda recuperação mantém o mesmo resultado, sem duplicar entradas na quarentena. `Jobs.remove` e o retry da exclusão usam o mesmo lock para impedir que dois comandos atuem simultaneamente sobre o mesmo estado.

O protocolo protege contra interrupções de processo e falhas transitórias testadas. Um rename visível não prova durabilidade após perda de energia. O software não faz sincronização física coordenada dos volumes com o SQLite. Durante uma falha de E/S realmente transitória, a versão é preservada e a falha fica explícita. Uma indisponibilidade prolongada do banco antes de registrar intenção pode exigir reinício controlado após restabelecer a escrita.

## Publicação e recuperação sob falha

- **Problema e causa.** Na implementação anterior, staging e destino podiam ficar sem transição recuperável após uma falha de operação. Um órfão no Origin podia ser servido por URL conhecida. Resíduos de retirada também permaneciam após a limpeza falhar.
- **Código e decisão.** `jobs.py` usa intenção persistida, validação de destino, movimentação privada sem remoção automática, e retry para `publicando` e `removendo`. `transcoder.py` distingue término forçado do FFmpeg de conteúdo inválido. Falhas de leitura que não comprovam ausência ou estrutura inválida são propagadas.
- **Alternativas.** Registrar operações em um banco adicional teria custo de operação. Limpar automaticamente nomes sem catálogo seria simples, mas poderia apagar bytes ainda recuperáveis. A máquina de estados e os renames foram suficientes para os casos examinados.
- **Teste.** `test_recovery.py` injeta falhas antes e depois de rename e commit, preserva uma publicação diante de erro de leitura e repete a recuperação. `robustness.py interrupt` termina o processo FFmpeg real no contêiner sintético. `robustness.py recover` compara SHA-256 do segmento retirado e confirma 404 no Origin.

## Concorrência e persistência

`Catalog.reserve` e `claim` usam `BEGIN IMMEDIATE`. A reserva inclui recebimento, fila, processamento e intenção de publicação. A escrita SQLite dentro do processo é serializada. `storage.exclusive_state` adiciona um lock Linux no volume privado para excluir outro Manager ou backup sobre o mesmo estado. O lock é cooperativo. A aplicação continua projetada para um escritor. O processo que detém o lock aguarda o worker antes de soltar o volume no encerramento normal. A parada do contêiner tem prazo e o próximo início reconcilia trabalho interrompido.

A imagem anterior registrou SQLite 3.46.1 com pacote Debian `libsqlite3-0 3.46.1-7`. `Catalog` passa para rollback journal (`DELETE`), fora das precondições do defeito raro de reset do WAL documentado pelo SQLite. O teste abre um catálogo em WAL com uma linha e comprova a troca e a preservação da linha. Essa é mitigação pelo modo de operação. A verificação e atualização das bibliotecas continua parte da revisão de implantação. [Documentação oficial do SQLite sobre WAL](https://www.sqlite.org/wal.html#the_wal_reset_bug)

Para um catálogo pequeno e um processo escritor, manter WAL junto a um lock estrito ou aceitar rollback journal eram alternativas. A segunda evita depender de backport não confirmado. O efeito de escala e a latência sob I/O lento continuam abertos.

Volumes nomeados persistem independentemente da imagem. A regressão registra um corpus com nomes, IDs, caminhos, manifestos e segmentos, cria backup e compara novamente depois do build/recreate. Mudar nome do projeto, UID de execução, esquema ou URL pública exige preservar explicitamente o contrato e preparar reversão.

## Isolamento e disponibilidade

`compose.yml` não interpola uma credencial obrigatória para avaliar o Origin. O Manager valida sua senha no startup e expõe as operações administrativas por autenticação. O Origin inicia sozinho em volume novo, com `nocopy: true` e montagem somente leitura. O Manager cria as árvores de trabalho e publica. O Origin já existente pode ser reiniciado ou recriado e buscar diretamente a versão no volume. A sonda `/healthz` prova que Nginx responde, enquanto GET + hash de mídia verifica entrega.

Manter `depends_on: service_healthy` simplificaria a ordem inicial, porém bloquearia a recuperação de Origin com mídia disponível. Um contêiner de inicialização extra também era opção. A montagem somente leitura e a criação dos diretórios pelo escritor permitem manter dois serviços. A entrega continua dependente do próprio volume e do Nginx.

## Backup e restauração

`backup.sh` só opera com o projeto parado. Python também usa `exclusive_state`, reduzindo o risco entre a checagem do shell e a abertura do estado. `backup.export` cria um snapshot do SQLite por sua API de backup e inclui HLS e áreas privadas de trabalho. O arquivo e checksum são montados em temporários no mesmo filesystem, com publicação final sem sobrescrita por hard link. O archive final é o indicador de que a dupla foi concluída.

`backup.restore` começa com volumes vazios, trava o estado e cria marcador privado. A extração ocorre em espaço de trabalho privado de cada volume. `validate_restore` verifica SQLite, correspondência de IDs/versões, estrutura HLS, ausência de segmentos excedentes e metadados de segmentos. O catálogo e os diretórios privados são movidos antes de promover toda a árvore pública por rename. Existe um marcador até o fim, para impedir um Manager sobre uma importação incompleta. Os testes comparam, por HTTP, hashes de **todos** os manifestos e segmentos do corpus. Um SHA-256 correto do archive verifica integridade em trânsito. A legitimidade do backup depende de manter arquivo e checksum sob controle da equipe.

Cópia de um SQLite operacional direto pelo filesystem, inclusive em modo WAL, e extração direta em árvores públicas foram rejeitadas. O ensaio local copia o backup para uma pasta do Debian fora dos volumes e restaura em projeto novo. Cópia para outro host, prazo de recuperação e retenção devem ser combinados para a VPS. Se houver marcador, mantenha os volumes para diagnóstico e use novos volumes em outro ensaio. A quarentena entra nas cópias, ocupa disco e exige decisão administrativa para descarte.

## Recursos, validação e acesso

`uploads.py` aplica tamanhos e tempo durante streaming e retorna 507 para baixa reserva ou escrita incompleta. `transcoder.py` estima espaço de saída e verifica a reserva durante o trabalho. O Compose limita CPU, memória e processos e rotaciona logs pelo driver `local`. As verificações por aplicação não reservam espaço contra outros processos. O ensaio de disco enche somente uma tmpfs limitada; a mitigação de armazenamento exige monitoramento do host e orçamento para HLS, logs, backup e itens em quarentena.

O laboratório fixa ambos os serviços a um mesmo núcleo via `cpuset`. Os tetos originais de memória dos contêineres somam 896 MiB, dentro de 4 GB. Isso permite observar contenção em amostra pequena. O Docker Desktop ainda tem seu próprio limite de RAM e overhead. O laboratório não equivale a toda uma VPS com RAM total fixada ou I/O de produção. [Referência Compose para cpuset](https://docs.docker.com/reference/compose-file/services/#cpuset)

A API usa Basic Auth e valida cabeçalho de ação e Origin do navegador; o Origin entrega somente HLS de caminhos permitidos. `origin/https-proxy.conf.example` prepara proxy Nginx no host para a Fase 02, com TLS, painel aceitando conexões loopback via túnel SSH, corpo/timeout e limites de requisição, e rota HLS direta sem cache no proxy. Para configurar no futuro, manter os binds internos em loopback, definir `MANAGER_URL=https://admin.example.test` e `ORIGIN_URL=https://origin.example.test` com os nomes efetivos e ajustar limites multipart em conjunto. Os nomes precisam constar no certificado. HTTPS e DNS efetivos, trust da chave SSH, regras de firewall, acesso externo, logs e plano de reversão exigem validação autorizada na Fase 02.

## Reprodução

Na raiz do Debian WSL2, sem selecionar o ambiente de uso, use portas livres 48180/48183, 48280/48283 e 48380/48383. O runner cria credenciais e projetos de teste exclusivos, aplica as limitações somente ao laboratório e para seus contêineres ao sair. Os volumes de laboratório ficam preservados para auditoria. As provas não usam mídia pessoal.

~~~bash
docker build -t minicdn-phase01-1-validation:local ./media-manager
MINICDN_TEST_EXCLUSIVE=1 bash tests/run_robustness.sh evidence/phase01_1/minha-execucao
~~~

O teste de conteúdo inválido recompõe um archive apenas com a fixture sintética. O teste de encerramento força `SIGKILL` somente no namespace de um contêiner do laboratório. Para interpretar resultados de cache futuramente, manter corpus congelado e registrar limites e estado de processamento. Esta fase não mede ganho de CDN.

## Comparação da implementação

| Situação | Antes da Fase 01.1 | Com a Fase 01.1 |
|---|---|---|
| Processo para entre o staging válido e a publicação | `processando` reunia conversão e intenção de publicar. Nem todo estágio reutilizável podia avançar. | `publicando` registra uma conversão validada. O worker e o startup retomam pelo staging ou pelo destino confirmado. |
| Exclusão interrompida | `removendo` permitia retomar no startup. A conclusão ainda dependia de novo pedido ou reinício em alguns casos. | O worker repete as transições com o mesmo lock da API. O procedimento aceita a presença ou ausência dos caminhos já retirados. |
| Dados sem vínculo | A correção pontual já recolhia pastas HLS e resíduos legados. | Agora também são preservados originais e staging abandonados, além de segmentos fora da playlist de uma versão válida. |
| Manager fora | Compose esperava saúde da aplicação antes de subir o Origin. | Origin inicia direto no volume e pode servir o corpus com Manager parado. |
| Snapshot e restore | SHA-256 e parada coordenada pelo shell. A extração preenchia a árvore final. | Lock do estado, escrita sem sobrescrita, extração privada e promoção da árvore pública após validação. |
| Economia de recursos | Limites por contêiner e verificações de espaço já presentes. | Escrita parcial rejeitada, logs limitados e ensaio sob núcleo compartilhado e tmpfs cheia. |
| Segurança operacional | Basic Auth e proteção local. TLS constava como plano. | Controle local revalidado e arquivo de referência para proxy HTTPS restrito preparado. |

## Matriz observada

Debian WSL2 x86_64, Docker CLI e Engine 29.9.3, Compose v5.7.1 e SQLite 3.46.1. A configuração de TLS foi validada numa execução de sintaxe com certificado sintético e contêiner sem rede. Os resultados da execução `20261126-robustness-03` estão resumidos na matriz abaixo. A equipe arquiva localmente o corpus, os logs e as medições por execução.

| Gate | Resultado observado | Limitação e evidência complementar |
|---|---|---|
| R01.1 | **PASSOU.** URL da pasta órfã e do segmento sem referência passou de 200 para 404. Bytes mantiveram o SHA-256 em quarentena. Resíduo legado, upload interrompido e staging órfão foram preservados. | Inventário executado no startup. Itens criados fora do protocolo enquanto o Manager está parado podem precisar de nova reconciliação. |
| R02.1 | **PASSOU.** Recuperação repetida mantém os dados e o catálogo. Falhas injetadas antes do rename e depois do rename/limpeza/SQL convergiram. A segunda recuperação idêntica não atualizou a linha. | Falhas nas janelas estreitas foram injetadas nos módulos. Indisponibilidade prolongada do disco/banco e queda de energia não foram ensaiadas. |
| R03.1 | **PASSOU.** Origin saudável em volume novo com catálogo ausente. Depois da publicação, o Origin com Manager parado entregou os nove objetos após start, restart e recriação. | O volume já publicado deve estar íntegro. A sonda HTTP simples não verifica o corpus. |
| R04.1 | **PASSOU.** Build do Manager com cache do BuildKit e recriação dos dois serviços mantiveram duas linhas, caminhos e nove hashes. | O ensaio mantém identidade do projeto e volumes. Não prova rollback entre versões de esquema nem build em host sem acesso aos registros. |
| R05.1 | **PASSOU.** Backup local fora dos volumes, cópia com SHA-256 e restore em volumes novos conservaram duas mídias e nove hashes. Checksum inválido e HLS ausente rejeitados. O restore inválido deixou marcador e área pública vazia. Segundo acesso ao estado foi recusado. | A cópia do laboratório fica no mesmo host. Cópia off-host, menor janela de recuperação e retenção da VPS continuam abertas. |
| R06.1 | **PASSOU.** SIGKILL real do FFmpeg, estado `falhou`, hash do original preservado, sem diretório público e publicação seguinte concluída. | As janelas exatas de publicação e remoção têm testes determinísticos de módulo. Não houve reboot abrupto do host. |
| R07.1 | **PASSOU.** Duas vagas ocupadas, terceira 429, DELETE ativo 409, desconexão liberou vagas, dois uploads concorrentes publicados e duas tentativas de DELETE convergiram. | Baixa concorrência controlada. Múltiplos escritores e carga sustentada continuam fora do modelo. |
| R08.1 | **PASSOU.** ENOSPC real em tmpfs de 1 MiB, upload recusado com 507 e escrita retomada após liberar espaço. Teste adicional de escrita curta passou. | Esgotamento simultâneo em SQLite/FFmpeg num disco compartilhado não foi executado. Monitoramento e alertas de produção continuam abertos. |
| R09.1 | **PASSOU no perfil de serviços.** Mesmo núcleo, tetos de 128 MiB e 768 MiB. Picos de 7,4 MiB no Origin e 44,9 MiB no Manager após recriação. | A VM WSL2 não teve RAM total fixada em 4 GB. A geração/upload/verificação do corpus levou 10,26 s com áudio e 9,33 s sem áudio. São tempos do fluxo local sintético, sem extrapolação para a VPS. |
| R10.1 | **PASSOU no local.** API negou acesso sem autenticação e escrita sem proteção ou de outra origem. Estágios e SQLite ficaram inacessíveis pelo Origin. Vazio, inválido e excesso chunked foram recusados. Modelo TLS passou no `nginx -t`. | Certificado válido de produção, DNS, SSH, regra de rede e exposição real ainda exigem validação específica da Fase 02. |

A primeira tentativa usou a imagem anterior para uma asserção nova de idempotência. Ela detectou uma atualização redundante de SQLite. A segunda comprovou as transições e o ensaio completo. A execução final incluiu o segmento excedente e repetiu a suíte. A Fase 01 mantém seus testes históricos de navegador e de player. As alterações desta fase foram verificadas por HTTP e testes de módulo, sem repetir a sessão do navegador.

## Riscos que seguem abertos

- **R08 e R11, críticos condicionais.** Exposição pública sem TLS/controle e perda da máquina sem cópia off-host são bloqueios de operação real. A fase local oferece modelo, proteção e prova de restore sintético.
- **R01, R04, R05 e R07.** Falhas prolongadas de armazenamento, falta de espaço do banco e FFmpeg no mesmo disco, retenção da quarentena e latência sob carga maior. A mitigação WAL no modo `DELETE` não substitui atualização de bibliotecas e revisão de segurança.
- **R06, R10 e R14.** Validar recursos no alvo, confirmar backup da coleção real antes de atualizar e ensaiar rollback para uma revisão e imagem conhecidas.
- **R03 e R13.** Reprodução em outra aba durante retirada e cache após remoção dependem de buffer, TTL e política futura. A Fase 03 precisa medir invalidação com corpus imutável.
