# Implantação do Origin na VPS

Guia administrativo. Para instalar e usar o portal com o Origin já publicado, consulte o [manual do integrante](manual-operacional.md).

## Estado atual

Em 27/11/2026, a revisão `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26` passou a operar como projeto `minicdn-abr`. Origin e Manager estão saudáveis nos binds de loopback originais. O projeto `minicdn` anterior está parado com seus volumes intactos. [Execução do F04-DEPLOY e rollback efetivo](#ativação-do-catálogo-e-do-abr-em-27112026)

## Implantação original de 27/11/2026

A revisão implantada na Fase 02 foi `dfca774a2ae54c422f683bc32cf726c04022014b`, conferida na `main` do repositório de produção antes da transferência. A produção usa dois contêineres Compose, com o Nginx do Debian terminando TLS e o Origin em Docker entregando HLS. O painel está acessível diretamente por HTTPS com Basic Auth desde a mudança manual de 27/11/2026. O proxy aplica limites de requisições e conexões. Use `VPS`, `origin.example.invalid` e `admin.example.invalid` como placeholders neste documento.

### Preparação informada pelo operador

- Hostinger KVM 1 na localização planejada Boston, 1 vCPU e 50 GB. Preparados Debian 13.8, Docker 29.10.1, Compose 5.8.1, Nginx 1.26.3 e Certbot 4.0.0. O operador aplicou atualização APT e reiniciou a VPS para validar persistência de SSH, Docker, swap e swappiness. O `fstab` anterior está em `/etc/fstab.minicdn.bak`.
- Chave ED25519 por conta pessoal, login direto de root e senhas desabilitados. Grupo do provedor preparado com TCP 22/80/443 e política de descarte. O operador confirmou a associação ativa do grupo no hPanel e validou login no console web de recuperação.
- DNS A com TTL 300 para Origin e Admin. Nginx do host responde 301 em HTTP e preserva webroot ACME. Certificados independentes com renovação automática, TLS 1.2/1.3, rejeição de SNI desconhecido. Expiração inicial informada em 25/02/2027. O operador executou `certbot renew --dry-run --run-deploy-hooks` e testou o hook de recarga. Backups anteriores em `/root/nginx-minicdn-baseline` e `/root/minicdn-http.bak`.
- Franquia anunciada de 4 TB e prazo histórico até 26/12/2026. Vigência, cobrança, renovação e política de excedentes precisam de confirmação no painel antes de experimentos longos.

### Inventário conferido durante a implantação

SSH com `StrictHostKeyChecking=yes`, fingerprint ED25519 comparado com o valor verificado pelo operador e `sudo -n` funcional durante a autorização temporária. Confirmados Debian 13.8, kernel 6.12.118+deb13-amd64, x86_64, 1 vCPU, 3,8 GiB RAM, EXT4 de 50 GB, swap 2 GiB, swappiness 10 e as versões de Docker, Compose, Nginx e Certbot acima. O timer Certbot estava ativo. A inspeção de `ss` encontrou 22, 80 e 443 e um listener do resolvedor em 5355. Do WSL, 5355, 8080 e 8083 ficaram inacessíveis por TCP. Isso mede o caminho externo amostrado. A política completa do provedor exige inspeção própria.

## Transferir e executar uma revisão

No WSL, compare a revisão pretendida com a origem privada. O pacote inclui somente arquivos Git, com dependências e imagens fixadas no Dockerfile e no Compose. Transfira pelo SSH verificado e compare `sha256sum` na chegada. Permissões privadas no diretório de implantação e no `.env` convivem com código legível pelo UID 10001 no contêiner. Na primeira extração, o `umask 077` retirou essa leitura e o Manager reiniciou com `PermissionError`. `chmod -R a+rX` na pasta da revisão corrigiu o build. Mantenha a subárvore fora do acesso de outros usuários com `/srv/minicdn` em 0700.

~~~sh
git archive --format=tar.gz -o release.tar.gz REVISAO
sha256sum release.tar.gz
scp release.tar.gz USUARIO@VPS:~/release.tar.gz
~~~

Primeira instalação na VPS. Para atualizar uma coleção em uso, faça a cópia verificada antes de trocar `current`. A pasta `releases/REVISAO` recebe somente o arquivo verificado.

~~~sh
sudo install -d -m 0700 -o "$(id -un)" -g "$(id -gn)" /srv/minicdn
cd /srv/minicdn
umask 077
mkdir -p releases/REVISAO backups
tar --no-same-owner -xzf ~/release.tar.gz -C releases/REVISAO
chmod -R a+rX releases/REVISAO
ln -s releases/REVISAO current
printf '%s\n' REVISAO > revision
cp current/.env.example .env
chmod 600 .env
~~~

Edite `/srv/minicdn/.env` na VPS. Use senha exclusiva com pelo menos 16 caracteres ASCII, gerada localmente, e mantenha `BIND_IP=127.0.0.1`, `ORIGIN_PORT=8080`, `MANAGER_PORT=8083`, `ORIGIN_URL=https://origin.example.invalid` e `MANAGER_URL=https://admin.example.invalid`. Ajuste os dois hostnames ao ambiente real. A implantação gerou uma senha aleatória no servidor sem imprimi-la no relatório. O runtime limita um FFmpeg e uma thread, 768 MiB/1 CPU para o Manager, 128 MiB/0,5 CPU para o Origin, corpo de arquivo de 256 MiB, duração de 600 s, processamento de 900 s e reserva de 512 MiB. O disco compartilhado e a retenção precisam de acompanhamento.

~~~sh
cd /srv/minicdn/current
sudo docker compose --env-file /srv/minicdn/.env config --quiet
sudo docker compose --env-file /srv/minicdn/.env up -d --build --wait
sudo docker compose --env-file /srv/minicdn/.env ps
curl -fsS http://127.0.0.1:8080/healthz
curl -fsS http://127.0.0.1:8083/healthz
~~~

Use caminho absoluto no `--env-file`. O link da revisão resolve para um caminho físico abaixo de `releases/`, o que altera o significado de `../.env`.

## Integrar o proxy e verificar acesso

O arquivo ativo é `/etc/nginx/sites-available/minicdn`, ligado por `sites-enabled`. O [modelo de referência](../origin/https-proxy.conf.example) usa hostnames e caminhos de exemplo. As zonas de requisições/conexões e o formato do log vão no contexto `http`. Preserve os vhosts existentes, o redirecionamento HTTP, o webroot ACME, os certificados, os hooks do Certbot e a rejeição de SNI desconhecido.

O Origin encaminha para `127.0.0.1:8080` sem cache no proxy. Na implantação inicial, o Admin encaminhava para `127.0.0.1:8083` apenas a partir do loopback. A verificação da reversão registrou os retornos temporários, com Origin 200 → 503 → 200 e Admin por loopback 401 → 403 → 401, além do webroot ACME nos dois nomes. A renovação simulada foi relatada pelo operador.

Depois, o operador removeu `allow 127.0.0.1`, `allow ::1` e `deny all` no Admin e manteve o proxy local em 8083, TLS e Basic Auth. O Admin aplica 5 requisições/s por IP, `burst=20 nodelay`, até 8 conexões contabilizadas por IP e 24 no virtual host, com 429 ao atingir um limite. Usa `proxy_cache off`, HTTP/1.1, `proxy_request_buffering off`, corpo de 257 MiB para acomodar um arquivo de até 256 MiB com o envelope multipart, timeout de corpo de 30 s e timeouts de leitura/envio ao upstream de 300 s. Os logs ficam em `/var/log/nginx/minicdn-admin-access.log` e `/var/log/nginx/minicdn-admin-error.log`.

O operador validou `sudo nginx -t` e recarregou o Nginx. Confirmou GET do Admin sem credencial em 401, Origin `/healthz` em 200, login e fluxo de vídeo. Em 40 GETs sem credencial, com até dez tarefas concorrentes, observou 28 respostas 401 e 12 respostas 429. A execução avalia os controles em conjunto. [Matriz de validação](validation.md)

O administrador preservou um backup do proxy funcional restrito ao túnel e uma cópia da configuração anterior ao encaminhamento da aplicação. Consulte o inventário privado do host para localizar os arquivos antes do rollback. [Rollback e operação por túnel](security.md#rollback-para-acesso-exclusivo-por-túnel)

## Backup, recuperação e rollback

A validação parou os dois serviços de produção enquanto o proxy ainda estava no estado temporário. `scripts/backup.sh` exportou catálogo e HLS de uma publicação sintética. Serviços voltaram saudáveis. Uma cópia privada saiu da VPS por SSH com SHA-256 conferido. A restauração usou projeto `minicdn-phase02-restore`, volumes vazios próprios, portas de loopback 18080/18083 e a mesma imagem do Manager. Após validar catálogo e seis objetos HLS, o projeto de restauração foi parado e seus volumes preservados.

~~~sh
cd /srv/minicdn/current
sudo docker compose --env-file /srv/minicdn/.env stop
sudo env COMPOSE_ENV_FILES=/srv/minicdn/.env bash scripts/backup.sh backup /srv/minicdn/backups/ARQUIVO.tar.gz
sudo docker compose --env-file /srv/minicdn/.env up -d --no-build --wait
~~~

O backup e seu checksum pertencem ao usuário executor. Use `sudo sha256sum` ou exporte por SSH para um arquivo local 0600 e valide o hash informado no checksum. Para restaurar em laboratório, crie um `COMPOSE_ENV_FILES` privado com outras portas, defina `COMPOSE_PROJECT_NAME` exclusivo, disponibilize a imagem correspondente ao Manager do projeto e use o mesmo script com `restore`. Suba com `up -d --no-build --wait`, confira manifesto, segmentos e catálogo e pare o laboratório. Defina retenção e copie backups das mídias reais regularmente para outro host quando houver dados reais.

**Rollback de aplicação.** A primeira implantação tem uma única revisão. Para futuras atualizações, preserve a imagem e a pasta anteriores, pare a escrita, confirme compatibilidade do catálogo e use um link temporário seguido de renomeação para trocar `current`. Reaplique a imagem/revisão conhecida com o mesmo projeto e variáveis. Atualize o arquivo `revision` após a validação. Se a versão anterior exigir um catálogo incompatível, restaure a cópia verificada em volumes novos e compare antes da troca. Nesta fase foram testados rollback do proxy, restart da aplicação e restore isolado.

## Operações privilegiadas executadas

- Inspeção com `sudo -n` de Docker/Compose, volumes, listeners, configuração efetiva do SSH, sintaxe e configuração do Nginx, executável do hook e checksums do backup.
- `install -d` em `/srv/minicdn`; build, subida, inspeção, logs, geração e decodificação sintéticas, amostragem de recursos, restart, stop, backup, tag da imagem e restore via Docker/Compose.
- Cópia da configuração do proxy, instalação do candidato, `nginx -t` e `systemctl reload nginx` na aplicação, na reversão e na reaplicação. Criação e remoção apenas do arquivo sintético exclusivo de validação ACME.
- Leitura do backup sintético com `sudo -n cat` sobre SSH para a verificação da cópia externa. Alterações de autenticação, usuários, firewall, DNS e sudoers pertencem ao administrador.

O operador relatou a revogação da exceção temporária de sudo e a verificação de que o comando passou a exigir senha. Os comandos de manutenção acima usam o sudo convencional. A confirmação do firewall no hPanel e o teste do console de recuperação também foram fornecidos pelo operador.

## Preparação para a 04.1

A revisão de desenvolvimento acrescenta `catalog-http.conf` e `catalog-location.conf` ao modelo de proxy HTTPS. O primeiro pertence ao contexto `http`. O segundo pertence exclusivamente ao vhost de mídia. Para uma implantação futura, alinhe a origem do portal, preserve o vhost Admin e valide backup, rollback e sintaxe antes de recarregar. Naquele momento, a VPS ainda usava a revisão da Fase 02. [Contrato e modelo do catálogo](public-catalog.md)

## Atualização conjunta do catálogo e do ABR

Este procedimento requer autorização específica para a VPS. Os testes locais da 04.2 precedem a janela de produção. Use as revisões e os nomes de volume verificados para a implantação real. O roteiro usa `minicdn` como projeto atual e `minicdn-abr` como projeto novo. Confira com `docker compose ls` e `docker volume ls`; um nome igual ao existente invalida o isolamento.

1. Empacote a revisão limpa pelo `git archive`, verifique SHA-256 antes e depois da transferência e construa o Manager candidato. Registre a revisão, imagem, projeto, data e checksum. Salve a configuração ativa do Nginx do host e a revisão anterior. Se possível, ensaie em portas de loopback diferentes com `ORIGIN_URL` e `MANAGER_URL` locais.
2. Abra uma janela de manutenção, suspenda os uploads, confirme que a fila terminou e pare os serviços atuais para fazer um snapshot coerente. Exporte com `scripts/backup.sh backup`, conferindo o projeto e o arquivo de ambiente. Faça uma cópia privada em outro host e verifique novamente o SHA-256. Mantenha espaço para o dump, a extração e dois conjuntos de volumes. O modo `restore` exige volumes vazios.
3. Na pasta da nova revisão, disponibilize a imagem para o novo projeto. Restaure o snapshot pré-ABR nos volumes novos e deixe os volumes anteriores desligados e preservados. Execute somente a versão nova sobre o novo projeto. Exemplo após verificar o projeto e as variáveis do passo anterior.

~~~sh
sudo docker compose -p minicdn-abr --env-file /srv/minicdn/.env build media-manager
sudo env COMPOSE_PROJECT_NAME=minicdn-abr COMPOSE_ENV_FILES=/srv/minicdn/.env \
  bash scripts/backup.sh restore /srv/minicdn/backups/pre-abr.tar.gz
sudo docker compose -p minicdn-abr --env-file /srv/minicdn/.env up -d --no-build --wait
curl -fsS http://127.0.0.1:8080/healthz
curl -fsS http://127.0.0.1:8083/healthz
~~~

4. Antes de publicar ABR, confira URLs e hashes das mídias fixas, catálogo, saúde dos dois serviços e limites de CPU, RAM e disco. O Origin Docker continua estático. Integre `origin/catalog-http.conf` no contexto HTTP e `origin/catalog-location.conf` somente no vhost HTTPS do Origin, apontando o upstream `minicdn_catalog_backend` a `127.0.0.1:8083`. Use uma configuração candidata, `nginx -t` e recarga. Preserve ACME, TLS, limites do Admin e portas privadas. Confira CORS, códigos de lista/detalhe e bloqueio de métodos. Registre também a versão do vhost ativado.
5. Valide upload sintético fixo/ABR, integridade e reprodução. Atualize os Edges que precisem consumir caminhos ABR com uma versão que reconheça as variantes. Um Edge antigo continua entregando mídia fixa e retorna 404 para as rotas novas. No futuro, o custo de ingestão deve ser medido na janela autorizada e separado de qualquer benchmark.

### Rollback ao Manager anterior ao ABR

O limite operacional é o começo da escrita na versão nova. Desde a migração do esquema, o procedimento usa volumes de rollback separados. Assim que houver alterações ou publicações novas, retornar ao snapshot pré-ABR torna esses dados temporariamente indisponíveis. Antes da troca, congele a escrita, faça um backup misto da revisão nova, confira o checksum e preserve os volumes com ABR desligados. Compartilhe com o responsável o inventário de dados pós-snapshot e obtenha aprovação para retornar a esse ponto.

1. Prepare outro projeto vazio. Use a **imagem nova** para `scripts/backup.sh restore-fixed` com o snapshot pré-migração. O modo verifica SHA-256 e versão zero do catálogo, rejeita o layout adaptativo e só ativa conteúdo após as validações. Backup misto ou snapshot já migrado é recusado. Se houver falha, mantenha os volumes isolados e abra outro projeto após investigação.
2. Use a **revisão antiga** somente nesses volumes restaurados pré-migração, no mesmo nome de projeto que recebeu o restore. Confira antecipadamente o mapeamento de volumes, as portas e o identificador da imagem. Suba e valide URL e SHA-256 dos objetos fixos. Reponha a configuração Nginx anterior à ativação do catálogo se o Manager de destino ainda não tiver a API pública. Valide sintaxe, HTTPS e ACME.
3. Registre revisão, volumes ativos e momento da última escrita admitida. Para voltar ao ABR, recoloque o projeto preservado com a revisão compatível ou restaure a cópia mista em volumes novos com `restore`. Reconcilie separadamente alterações realizadas depois do retorno ao esquema antigo. A ferramenta mantém snapshots independentes e não mescla catálogos.

Trocar apenas a pasta ou o symlink da revisão, mantendo os volumes ABR sob o Manager antigo, pode provocar quarentena na inicialização. O retorno local exercita o baseline 04.1. A correspondência da imagem histórica da VPS precisa ser conferida na janela autorizada.

[Implementação ABR](adaptive-hls.md) · [Resultados locais](validation.md)

## Pré-inspeção da ativação conjunta - F04-DEPLOY

A autorização da 04.1 e da 04.2 cobre a implantação controlada. Na primeira inspeção, `/srv/minicdn/revision` e `readlink -f /srv/minicdn/current` apontaram para `dfca774a2ae54c422f683bc32cf726c04022014b`. O SHA da candidata `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26` foi conferido no Git local e no GitHub. O pacote foi gerado por `git archive` e mantido na estação.

SSH via conta administrativa e host key ED25519 fixada passou. O daemon Docker exige privilégio, e `sudo -n docker version` estava indisponível para a conta de implantação. O serviço antigo continuou ativo durante a inspeção. Nenhuma janela de manutenção foi aberta. Backup, restauração, cutover e testes aguardaram a liberação administrativa. A sessão seguinte concluiu esses itens.

### Precondições e ordem para retomar

1. Conferir inventário de `minicdn`, mapeamentos, volume de mídia/estado, fila, cotas e saúde via Docker. Confirmar que `minicdn-abr`, `minicdn-abr_media`, `minicdn-abr_catalog` e `minicdn-abr_default` estão livres. Usar a estimativa inicial de duas vezes a alocação de mídia/estado, mais 6 GiB reservados para build e margem. Reavaliar se houver uploads durante o preflight.
2. Transferir o pacote, conferir SHA-256, validar Compose e construir a imagem antes da janela de manutenção. Copiar, com acesso privado, o vhost do Nginx que está ativo e confirmar seu hash. O candidato preserva a configuração existente e acrescenta ao Origin somente os includes públicos e o upstream loopback.
3. Suspender mutações no Admin com resposta temporária 503, deixar os trabalhos pendentes terminarem e exportar o estado consistente. Conferir SHA-256 e validar a cópia externa antes de restaurar nos volumes novos de `minicdn-abr`. Validar a migração e os HLS legados no loopback, com portas alternativas durante a coexistência se necessário.
4. Na troca, o projeto antigo fica parado e com a revisão, configuração e volumes originais preservados. Ativar uma única infraestrutura em 8080/8083, ambas no loopback. Rodar `nginx -t` antes de cada reload. Preservar HTTPS, ACME, renovação e limites do Admin. Manter a suspensão de mutações públicas até o smoke do candidato, com upload sintético por canal administrativo controlado.
5. No rollback, bloquear novas escritas, fazer novo backup externo do estado candidato se houve publicações e preservar os dois conjuntos de volumes. Repor o vhost anterior e subir o `minicdn` com a revisão antiga somente em seus volumes pré-migração. Validar URLs e hashes antes de reabrir o Admin. Eventuais dados novos continuam recuperáveis com o Manager compatível no projeto `minicdn-abr`.

## Ativação do catálogo e do ABR em 27/11/2026

A implantação ocorreu na janela autorizada pelo operador, com verificação da chave do servidor, autenticação SSH por chave e `sudo -n` para Docker, Nginx e recargas. A pré-inspeção privilegiada confirmou 44.824.485.888 bytes livres frente a uma reserva estimada de 6.448.308.224 bytes, banco íntegro no esquema 0, uma mídia publicada e fila vazia. Os nomes reservados para `minicdn-abr` estavam livres. O build da revisão candidata terminou antes da janela de manutenção.

| Ativo | Estado final |
|---|---|
| Arquivo de revisão e link ativo | `/srv/minicdn/revision` e `/srv/minicdn/current` apontam para `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26`. O pacote transferido conferiu por SHA-256 `e9a845a1e024a754e85663596788c10331a52150acca48ad2821f1fc01eb7d40`. |
| Projeto em produção | `minicdn-abr`, rede `minicdn-abr_default`, volumes `minicdn-abr_media` e `minicdn-abr_catalog`. Origin em 127.0.0.1:8080 e Manager em 127.0.0.1:8083. Imagem do Manager `sha256:94bc86750f995f1500b122a7e4ee45eb152cb91feebfbd4bbb199f48b1e65d7f`. |
| Projeto original | `minicdn` parado. Release `dfca774a2ae54c422f683bc32cf726c04022014b`, rede `minicdn_default` e volumes `minicdn_media` e `minicdn_catalog` preservados. O laboratório da Fase 02 também continuou parado. |
| Snapshot pré-ABR | `backups/f04-pre-40f3ba6.tar.gz` na VPS e cópia privada externa no WSL. Tamanho de 2.865.624 bytes e SHA-256 igual nos dois lados, `be817a99c52f4903837ffd5bb3b1fc36740b8d178d08e164677f3fa6ec5edeb3`. Arquivo e checksum ficam fora do Git. |
| Proxy de retorno | `/srv/minicdn/deploy-04-40f3ba6/proxy-original.conf`. SHA-256 `d65e5f0867617e6be881c72ec3f1c07b455d7ed155100e9166c91d1f65e57a9f`. A cópia original e as variantes de manutenção ficaram em diretório privado. |

### Comandos e ordem executados

1. Inventário com `docker compose ls --all`, `docker volume ls`, `docker network ls`, `docker inspect`, `docker stats` e consulta SQLite em modo somente leitura. O arquivo `.env` permaneceu privado e foi reutilizado no host como parâmetro absoluto de Compose.
2. `git archive` e transferência SSH do pacote versionado. `sha256sum`, `tar -xpzf`, `docker compose -p minicdn-abr ... config --quiet` e `build media-manager` prepararam a candidata.
3. `install`, `nginx -t` e `systemctl reload nginx` ativaram uma resposta 503 temporária para mutações públicas no Admin. Após conferir a fila, `docker compose -p minicdn ... stop` parou os dois serviços. `run --rm --no-deps -T media-manager python -m app.backup export` produziu o backup. O Origin antigo voltou sozinho enquanto o checksum e o gzip da cópia externa eram conferidos.
4. A imagem nova executou `app.backup import` nos volumes novos. O Manager migrou o SQLite para o esquema 1 e classificou o registro anterior como fixo. O ensaio em 18080/18083 preservou seis hashes. Na troca, o Origin antigo ficou desligado, a candidata subiu nos binds definitivos e os seis hashes foram conferidos novamente no loopback e pelo HTTPS público. As portas de homologação foram encerradas.
5. Os fragmentos do catálogo foram instalados com `install` e o vhost recebeu apenas as rotas públicas e o upstream para 8083. A sintaxe passou antes de cada recarga. O Admin autenticado, TLS, HTTP 301 e tratamento da rota ACME foram verificados. O timer continuou ativo. A validação usou um caminho ACME ausente para confirmar o 404 da localização, com emissão e renovação simulada já documentadas na Fase 02.
6. Dois uploads sintéticos foram executados sequencialmente pelo canal administrativo local do Manager. O progresso, hashes, modo fixo, ABR e reprodução foram verificados. Depois do smoke, somente esses IDs foram excluídos. O proxy voltou a aceitar escritas, o painel autenticado respondeu 200 e `current` e `revision` foram atualizados. A credencial administrativa foi usada no próprio contêiner para a verificação HTTPS e permaneceu fora de arquivos de evidência, terminal e Git.

### Retorno ao projeto original

Congele escritas no proxy e aguarde a fila. Pare o projeto `minicdn-abr` com `docker compose ... stop`. Se houver publicações ou mudanças desde a troca, exporte o estado desse projeto com `scripts/backup.sh backup`, usando `COMPOSE_PROJECT_NAME=minicdn-abr` e `COMPOSE_ENV_FILES=/srv/minicdn/.env` no diretório da release nova. Use um nome novo de arquivo, valide o checksum e confira a cópia externa antes de ativar a coleção anterior. Os volumes `minicdn-abr_*` ficam preservados.

Com a escrita suspensa, as portas liberadas e o backup verificado, confira que o projeto parado usa os mounts `minicdn_media` e `minicdn_catalog`. Execute a release anterior sobre esses volumes e restaure o proxy original.

~~~sh
old=/srv/minicdn/releases/dfca774a2ae54c422f683bc32cf726c04022014b
sudo docker compose -p minicdn --project-directory "$old" --env-file /srv/minicdn/.env up -d --no-build --wait
sudo install -m 0644 -o root -g root /srv/minicdn/deploy-04-40f3ba6/proxy-original.conf /etc/nginx/sites-available/minicdn
sudo nginx -t && sudo systemctl reload nginx
~~~

Confira HTTPS, Admin e SHA-256 legados. Atualize `current` e `revision` para a release anterior depois da validação. O proxy original retira a rota pública de catálogo ao voltar para a release da Fase 02.

O ensaio local anterior comprovou a recusa de backup ABR por `restore-fixed`. Nesta operação houve restauração do snapshot original e preparação do retorno com a release, os mounts antigos e o proxy preservados. A produção permaneceu na candidata após validar o corte. Um retorno depois de novas alterações exige conciliar os dois pontos de recuperação separadamente.

A revogação da permissão temporária de sudo cabe ao operador. [Resultados e limites](validation.md#f04-deploy---validação-operacional)

## Inspeção somente leitura da 04.7-WAN

A revisão observável em `/srv/minicdn/revision` e no link ativo foi `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26`. A chave ED25519 fixada foi verificada, e o SSH executou `cat` e `readlink` da revisão, `uname`, `nproc`, `free`, `df`, `ps -C ffmpeg`, `uptime`, versão de Nginx e testes de legibilidade dos logs. As inspeções observaram zero processos FFmpeg. Os logs de entrada do Origin estavam fora das permissões efetivas da conta. Os GET/HEAD públicos respeitaram a janela autorizada. [Resultados](wan-validation.md)

A proposta de correlação exata, fora do ensaio realizado, consiste em emitir `X-Request-ID` nas respostas de mídia do Origin, incluí-lo no cabeçalho CORS de exposição aplicável e registrar o ID próprio e o recebido do Edge em log dedicado, com método, URI, status e bytes. A validação futura deve preservar TAO/CORS, escopo do vhost, cabeçalhos de segurança e ACME. Exportar somente a janela e os IDs do ensaio, em vez de compartilhar logs integrais da VPS. O ensaio não incluiu a alteração do vhost nem a extração desses registros.

## Pré-verificação autorizada das capas - 13/12/2026

O SSH autenticou como conta de implantação com a chave do host fixada. A revisão ativa continuou em `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26`. A VPS informou cerca de 42 GB livres. A saúde local de Manager e Origin respondeu, o Admin HTTPS retornou 401 sem credencial e o catálogo público preservou CORS para o portal em loopback. A revisão candidata foi empacotada localmente com checksum e somente os arquivos de execução da funcionalidade.

A operação privilegiada ficou bloqueada porque `sudo -n` exigiu senha nos comandos de Docker e Nginx. Não houve transferência de arquivos, criação de backup de produção, troca de serviços, recarga do proxy ou adição de capa. A continuação depende da liberação confirmada na conta de implantação.

## Capas implantadas em 13/12/2026

O projeto Compose `minicdn-abr` passou para a revisão `thumbnails-20261214T023405-1e2d4a2e` (identificador em UTC). O Media Manager foi reconstruído a partir da revisão implantada com os arquivos da funcionalidade, e o Origin foi recriado com sua imagem Nginx original e a rota de capa. O proxy HTTPS do Admin passou de 257 MiB para 260 MiB no limite do corpo multipart. Os demais limites, a autenticação, certificados e CORS foram preservados. O Nginx do Origin e o proxy foram validados com `nginx -t` antes de ativar a configuração.

O backup privado `/srv/minicdn/backups/thumbnails-20261214T023405-1e2d4a2e` contém a configuração do Nginx, o ambiente, a revisão, as imagens anteriores e os arquivos completos dos volumes de mídia e SQLite. O `SHA256SUMS` foi conferido na VPS. Os serviços passaram a usar volumes clonados, mantendo intactos os volumes originais `minicdn-abr_media` e `minicdn-abr_catalog`. Os 418 hashes de manifestos e segmentos HLS e os registros SQLite coincidiram antes e depois do corte.

O Admin respondeu 401 sem autenticação e aceitou a adição autenticada de uma capa temporária por HTTPS. O catálogo anunciou o caminho com CORS para o portal local, e o Origin serviu JPEG. No Chrome, a capa apareceu no destaque e no card usando o código do portal local atualizado. Removi a capa após o teste. A URL retornou 404, o catálogo preservou o identificador e conferi novamente os hashes HLS e a saúde dos serviços. A validação não reproduziu nem republicou mídia.

### Reversão das capas

Antes de reverter, bloqueie alterações no Admin, aguarde a fila e faça novo backup dos volumes da revisão ativa para preservar publicações ou capas posteriores à troca. Os volumes originais representam o estado imediatamente anterior à implantação. O Manager antigo deve voltar sobre esses volumes, pois sua recuperação pode mover capas de mídias adaptativas para quarentena se receber os volumes da revisão atual.

Use o diretório da revisão anterior e os IDs de imagem registrados em `rollback-target`. Confira os arquivos do backup com `sudo sha256sum -c SHA256SUMS`. Suba Origin e Media Manager com `docker compose -p minicdn-abr --env-file /srv/minicdn/.env -f /srv/minicdn/releases/40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26/compose.yml up -d --no-build --pull never --force-recreate --wait origin media-manager`. Aponte `current` para a revisão anterior por troca atômica do link. Reponha `revision.before` e `nginx-site.before` nos caminhos originais. Execute `nginx -t` antes da recarga e confirme a saúde, o Admin e o catálogo antes de reabrir as alterações.
