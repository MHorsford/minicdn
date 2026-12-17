# Acesso administrativo à Mini-CDN

As credenciais do painel administrativo são independentes das permissões do [gateway de apresentação](../public/README.md). A configuração privada dos nomes e endereços está descrita no [guia de instalação](instalacao.md#endereços-da-infraestrutura).

## Acesso direto por HTTPS

Desde 27/11/2026, os dois integrantes acessam o hostname HTTPS do Admin pelo navegador, com uma única conta Basic Auth da aplicação. A equipe compartilha a senha apenas por canal privado. O SSH continua sendo usado para administrar a VPS. Contas, chaves SSH e senhas Linux são individuais.

O Nginx do host recebe tráfego em 443 e encaminha o Admin para `127.0.0.1:8083`. O FastAPI autentica o painel, o catálogo e as mutações. As rotas de saúde e os arquivos estáticos são acessíveis sem credencial. As mutações exigem `X-MiniCDN-Action: 1` e, quando presente, o `Origin` deve coincidir com `MANAGER_URL`. O Origin limita o CORS ao endereço configurado do painel. A distribuição HLS é pública para quem conhece a URL.

O acesso direto facilita a apresentação, mas permite que qualquer cliente da internet chegue ao virtual host administrativo, tente autenticar-se e pressione seus recursos. TLS, Basic Auth, firewall, portas Docker vinculadas ao loopback e limites de upload continuam aplicados. No Admin, o Nginx usa taxa média de 5 requisições/s por IP com `burst=20 nodelay`, mais 8 conexões contabilizadas por IP e 24 no virtual host. Ambos respondem 429 ao limitar. IPs compartilhados por NAT também compartilham os limites por IP. O controle de conexões conta requisições em processamento após a leitura dos cabeçalhos HTTP. Ataques distribuídos e uso de credencial comprometida continuam sendo riscos residuais. [Limite de requisições](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html) · [Limite de conexões](https://nginx.org/en/docs/http/ngx_http_limit_conn_module.html)

O log de acesso dedicado registra IP, horário, método, URI sem query string, status, bytes e tempo. A conta compartilhada impede atribuir individualmente as ações do painel. Para retirar o acesso de um integrante, rotacione a senha do painel. A revogação de uma chave SSH controla apenas o acesso à VPS. Preserve logs localmente com acesso restrito e confira rotação e retenção, especialmente para o log de erros. [Operação](operations.md)

## Rollback para acesso exclusivo por túnel

O operador guardou o virtual host funcional com restrição de loopback. Substitua o valor de `backup_tunel` pelo caminho confirmado no inventário privado do host. O roteiro abaixo é para uso futuro pelo administrador. Em sessão SSH já aberta, preserve a configuração vigente em um novo arquivo e confira se o backup do túnel conserva os demais ajustes que precisam continuar ativos.

~~~sh
site=/etc/nginx/sites-available/minicdn
backup_tunel="/CAMINHO/DO/BACKUP-DO-TUNEL"
save="/root/minicdn-admin-public-$(date -u +%Y%m%dT%H%M%SZ).bak"
sudo test ! -e "$save" &&
  sudo cp -a -- "$site" "$save" &&
  sudo cp -a -- "$backup_tunel" "$site" &&
  sudo nginx -t &&
  sudo systemctl reload nginx
~~~

Se a sintaxe falhar, restaure a cópia recém-criada, revalide com `sudo nginx -t` e então recarregue. Após o rollback, confirme fora da VPS que um **GET** no Admin recebe 403 e o Origin `/healthz` continua em 200. Pelo túnel, espere 401 sem credencial e valide a autenticação. Confira TLS e webroot ACME dos dois vhosts. A troca do arquivo não recria contêineres e mantém a senha atual. Essa reversão após a abertura pública está documentada para recuperação futura.

### Abrir o túnel no modo restrito

Verifique a chave do host por canal confiável e substitua os placeholders. Mantenha o SSH aberto enquanto usa o navegador.

~~~sh
ssh -N -T -o ExitOnForwardFailure=yes -L 127.0.0.1:8443:127.0.0.1:443 USUARIO@VPS
curl --connect-to admin.example.invalid:443:127.0.0.1:8443 https://admin.example.invalid/api/media
~~~

No Chrome, use um perfil separado e o argumento `--host-resolver-rules="MAP admin.example.invalid 127.0.0.1:8443"`. Navegue para o hostname HTTPS sem sufixo de porta. Isso preserva hostname, SNI, certificado e origem HTTP. Se o túnel rodar no WSL e o navegador no Windows, confira que o Windows alcança a porta local 8443.

## Acesso SSH de outro integrante

Se houver necessidade de operar a VPS, o integrante gera um par individual com `ssh-keygen -t ed25519` em sua máquina e envia somente o arquivo `.pub` ao administrador. O administrador confirma o fingerprint, cria uma conta própria sob autorização específica e configura `~/.ssh` com 0700 e `authorized_keys` com 0600, ambos pertencentes à conta. Evite `sudo` ou grupo `docker` para quem só precisa do painel. O integrante verifica o fingerprint do servidor por canal confiável e testa a própria sessão; a sessão já validada do operador serve de contingência.

## Catálogo público e credenciais

A implementação 04.1 define duas rotas GET de catálogo público. A API administrativa em `/api/media` continua protegida. Quando houver implantação autorizada, mantenha o proxy do catálogo restrito, o CORS do portal explícito e a conta do painel fora dos clientes de leitura. [Fronteiras e limites](public-catalog.md)
