# Acesso administrativo ao Mini-CDN

## Túnel SSH e autenticação da aplicação

O Admin tem um hostname e certificado válidos. O Nginx da VPS aplica a política de loopback à conexão TCP e o FastAPI valida Basic Auth. As mutações exigem `X-MiniCDN-Action: 1` e, quando presente, o `Origin` deve coincidir com `MANAGER_URL`. O player recebe HLS do hostname público. O Origin autoriza essa origem no CORS e monta o volume apenas para leitura.

A partir da máquina do operador, abra o túnel mantendo a sessão ativa. Para o primeiro acesso, confira a chave do servidor com o fingerprint ED25519 obtido de um canal confiável. Substitua os placeholders pelos nomes reais.

~~~sh
ssh -N -T -o ExitOnForwardFailure=yes -L 127.0.0.1:8443:127.0.0.1:443 USUARIO@VPS
curl --connect-to admin.example.invalid:443:127.0.0.1:8443 https://admin.example.invalid/api/media
~~~

O `curl` sem credencial retorna 401 pelo túnel. Para o Chrome, abra uma instância com perfil separado e o argumento `--host-resolver-rules="MAP admin.example.invalid 127.0.0.1:8443"`. Use `https://admin.example.invalid/` na barra, sem sufixo de porta. A regra redireciona a conexão preservando hostname, SNI, certificado e origem HTTP. No Windows com o SSH em WSL, verifique antes se o Windows alcança o túnel pelo loopback. Com o SSH executado no próprio sistema do navegador, o listener fica diretamente acessível. O acesso externo direto ao hostname retorna 403. A credencial inicial do painel foi gerada na VPS. O operador autorizado pode consultá-la numa sessão SSH privada em `/srv/minicdn/.env`. As mídias publicadas no Origin ficam acessíveis a quem souber o endereço HLS.

## Segundo integrante

1. O integrante executa `ssh-keygen -t ed25519` localmente, com frase secreta, e envia **somente** o arquivo `.pub` ao administrador por canal conhecido. Cada integrante usa uma conta de sistema própria. O administrador confirma identidade e fingerprint da chave recebida.
2. O administrador, com autorização específica, cria a conta individual sem `sudo` ou grupo `docker` para operação pelo túnel. Configura `~/.ssh` com 0700 e `authorized_keys` com 0600, ambos pertencentes à conta nova. Pode limitar a chave ao encaminhamento administrativo com `restrict,port-forwarding,permitopen="127.0.0.1:443"` e atribuir shell `/usr/sbin/nologin` para uma conta dedicada a túnel. Confirme as opções da versão de OpenSSH no servidor e teste com `ssh -NT` antes do uso.
3. O integrante verifica a chave do servidor independentemente e abre o próprio túnel. O administrador mantém uma sessão existente enquanto testa uma segunda sessão. Depois, valida 401 sem credencial do painel e acesso autenticado quando aplicável.
4. A versão implantada tem **uma conta do painel** configurada por `ADMIN_USER` e `ADMIN_PASSWORD`. Para cumprir a regra de senhas individuais, mantenha o upload autenticado com o operador atual e faça a validação conjunta por sessão acompanhada. Contas individuais do painel ou um segundo acesso de escrita dependem de decisão de escopo. O acesso SSH individual pode ser habilitado sem distribuir a senha do painel.

A geração de uma conta adicional é um procedimento documentado. A implantação atual usou apenas a conta autorizada. Backups, credenciais, chaves, IPs de infraestrutura, logs brutos e cópias de configuração com nomes reais ficam em armazenamento privado.
