# Implantação do Origin na VPS

## Estado de 27/11/2026

A revisão de aplicação implantada é `dfca774a2ae54c422f683bc32cf726c04022014b`, conferida na `main` do repositório de produção antes da transferência. A produção usa dois contêineres Compose, com o Nginx do Debian terminando TLS e o Origin em Docker entregando HLS. O painel só aceita conexões que chegam ao Nginx pelo loopback da VPS. Use `VPS`, `origin.example.invalid` e `admin.example.invalid` como placeholders neste documento.

### Preparação informada pelo operador

- Hostinger KVM 1 na localização planejada Boston, 1 vCPU e 50 GB. Preparados Debian 13.8, Docker 29.10.1, Compose 5.8.1, Nginx 1.26.3 e Certbot 4.0.0. O operador aplicou atualização APT e reiniciou a VPS para validar persistência de SSH, Docker, swap e swappiness. O `fstab` anterior está em `/etc/fstab.minicdn.bak`.
- Chave ED25519 por conta pessoal, login direto de root e senhas desabilitados. Grupo do provedor preparado com TCP 22/80/443 e política de descarte. O vínculo ativo no painel segue pendente de confirmação visual.
- DNS A com TTL 300 para Origin e Admin. Nginx do host responde 301 em HTTP e preserva webroot ACME. Certificados independentes com renovação automática, TLS 1.2/1.3, rejeição de SNI desconhecido. Expiração inicial informada em 25/02/2027. O operador executou `certbot renew --dry-run --run-deploy-hooks` e testou o hook de recarga. Backups anteriores em `/root/nginx-minicdn-baseline` e `/root/minicdn-http.bak`.
- Franquia anunciada de 4 TB e prazo histórico até 26/12/2026. Vigência, cobrança, renovação e política de excedentes precisam de confirmação no painel antes de experimentos longos.

### Inventário conferido durante a implantação

SSH com `StrictHostKeyChecking=yes`, fingerprint ED25519 comparado com o valor verificado pelo operador e `sudo -n` funcional. Confirmados Debian 13.8, kernel 6.12.118+deb13-amd64, x86_64, 1 vCPU, 3,8 GiB RAM, EXT4 de 50 GB, swap 2 GiB, swappiness 10 e as versões de Docker, Compose, Nginx e Certbot acima. O timer Certbot estava ativo. A inspeção de `ss` encontrou 22, 80 e 443 e um listener do resolvedor em 5355. Do WSL, 5355, 8080 e 8083 ficaram inacessíveis por TCP. Isso mede o caminho externo amostrado. A política completa do provedor exige inspeção própria.

## Transferir e executar uma revisão

No WSL, compare a revisão pretendida com a origem privada. O pacote inclui somente arquivos Git, com dependências e imagens fixadas no Dockerfile e no Compose. Transfira pelo SSH verificado e compare `sha256sum` na chegada. Permissões privadas no diretório de implantação e no `.env` convivem com código legível pelo UID 10001 no contêiner. Na primeira extração, o `umask 077` retirou essa leitura e o Manager reiniciou com `PermissionError`. `chmod -R a+rX` na pasta da revisão corrigiu o build. Mantenha a subárvore fora do acesso de outros usuários com `/srv/minicdn` em 0700.

~~~sh
git archive --format=tar.gz -o release.tar.gz REVISAO
sha256sum release.tar.gz
scp release.tar.gz minicdn-deploy@VPS:~/release.tar.gz
~~~

Primeira instalação na VPS. Para atualizar uma coleção em uso, faça a cópia verificada antes de trocar `current`. A pasta `releases/REVISAO` recebe somente o arquivo verificado.

~~~sh
sudo -n install -d -m 0700 -o "$(id -un)" -g "$(id -gn)" /srv/minicdn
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
sudo -n docker compose --env-file /srv/minicdn/.env config --quiet
sudo -n docker compose --env-file /srv/minicdn/.env up -d --build --wait
sudo -n docker compose --env-file /srv/minicdn/.env ps
curl -fsS http://127.0.0.1:8080/healthz
curl -fsS http://127.0.0.1:8083/healthz
~~~

Use caminho absoluto no `--env-file`. O link da revisão resolve para um caminho físico abaixo de `releases/`, o que altera o significado de `../.env`.

## Integrar o proxy e verificar acesso

O arquivo ativo é `/etc/nginx/sites-available/minicdn`, ligado por `sites-enabled`. Foi exportada cópia prévia em `/root/nginx-minicdn-phase02-preproxy.conf`. Apenas os dois `location /` nos vhosts TLS mudaram. O Origin encaminha para `http://127.0.0.1:8080` com `proxy_cache off`. O Admin aplica `allow 127.0.0.1`, `allow ::1`, `deny all` antes de encaminhar para `http://127.0.0.1:8083`. Preserva `Host`, sobrescreve `X-Forwarded-For` com o endereço da conexão e informa `X-Forwarded-Proto https`. Usa HTTP/1.1, `proxy_request_buffering off`, `client_max_body_size 257m`, `client_body_timeout 30s`, `proxy_send_timeout 300s` e `proxy_read_timeout 300s`. O envelope multipart explica a diferença entre 257 MiB no proxy e 256 MiB de arquivo na aplicação. Os logs de acesso do Admin foram desabilitados no local de proxy. Consulte a documentação oficial das diretivas. [Controle por endereço](https://nginx.org/en/docs/http/ngx_http_access_module.html) · [Proxy HTTP](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

Para instalar um candidato revisado, faça uma cópia com `sudo -n cp -a`, instale com `sudo -n install -m 0644 -o root -g root`, rode `sudo -n nginx -t` e então `sudo -n systemctl reload nginx`. Se a validação falhar, recoloque o backup e valide antes de recarregar. Essa reversão foi exercitada antes de restabelecer o encaminhamento definitivo. Resultado observado no loopback dos vhosts, na ordem proxy → rollback → proxy, foi Origin 200 → 503 → 200 e Admin sem credencial 401 → 403 → 401. Teste de fora confirmou Admin 403 e Origin 200 nas mídias. O webroot ACME serviu um arquivo descartável em ambos os nomes, e Certbot.timer e o hook executável foram conferidos. A renovação simulada é evidência do operador.

Para o túnel e o cadastro de outro integrante, consulte o [guia de segurança](security.md).

## Backup, recuperação e rollback

A validação parou os dois serviços de produção enquanto o proxy ainda estava no estado temporário. `scripts/backup.sh` exportou catálogo e HLS de uma publicação sintética. Serviços voltaram saudáveis. Uma cópia privada saiu da VPS por SSH com SHA-256 conferido. A restauração usou projeto `minicdn-phase02-restore`, volumes vazios próprios, portas de loopback 18080/18083 e a mesma imagem do Manager. Após validar catálogo e seis objetos HLS, o projeto de restauração foi parado e seus volumes preservados.

~~~sh
cd /srv/minicdn/current
sudo -n docker compose --env-file /srv/minicdn/.env stop
sudo -n env COMPOSE_ENV_FILES=/srv/minicdn/.env bash scripts/backup.sh backup /srv/minicdn/backups/ARQUIVO.tar.gz
sudo -n docker compose --env-file /srv/minicdn/.env up -d --no-build --wait
~~~

O backup e seu checksum pertencem ao usuário executor. Use `sudo -n sha256sum` ou exporte por SSH para um arquivo local 0600 e valide o hash informado no checksum. Para restaurar em laboratório, crie um `COMPOSE_ENV_FILES` privado com outras portas, defina `COMPOSE_PROJECT_NAME` exclusivo, disponibilize a imagem correspondente ao Manager do projeto e use o mesmo script com `restore`. Suba com `up -d --no-build --wait`, confira manifesto, segmentos e catálogo e pare o laboratório. Defina retenção e copie backups das mídias reais regularmente para outro host quando houver dados reais.

**Rollback de aplicação.** A primeira implantação tem uma única revisão. Para futuras atualizações, preserve a imagem e a pasta anteriores, pare a escrita, confirme compatibilidade do catálogo e use um link temporário seguido de renomeação para trocar `current`. Reaplique a imagem/revisão conhecida com o mesmo projeto e variáveis. Atualize o arquivo `revision` após a validação. Se a versão anterior exigir um catálogo incompatível, restaure a cópia verificada em volumes novos e compare antes da troca. Nesta fase foram testados rollback do proxy, restart da aplicação e restore isolado.

## Operações privilegiadas executadas

- Inspeção com `sudo -n` de Docker/Compose, volumes, listeners, configuração efetiva do SSH, sintaxe e configuração do Nginx, executável do hook e checksums do backup.
- `install -d` em `/srv/minicdn`; build, subida, inspeção, logs, geração e decodificação sintéticas, amostragem de recursos, restart, stop, backup, tag da imagem e restore via Docker/Compose.
- Cópia da configuração do proxy, instalação do candidato, `nginx -t` e `systemctl reload nginx` na aplicação, na reversão e na reaplicação. Criação e remoção apenas do arquivo sintético exclusivo de validação ACME.
- Leitura do backup sintético com `sudo -n cat` sobre SSH para a verificação da cópia externa. Alterações de autenticação, usuários, firewall, DNS e sudoers pertencem ao administrador.

O administrador deve **revogar manualmente o sudo sem senha temporário** concedido para a implantação. Compare a recuperação e o acesso posterior em sessão SSH já aberta. Confira também no hPanel se a VPS está associada ao grupo de firewall configurado.
