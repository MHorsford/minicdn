# Acesso remoto para apresentação

O gateway Nginx encaminha as solicitações do navegador ao portal, ao Controller e aos servidores de vídeo. O gateway roda no computador do operador e não mantém cache. A apresentação requer o perfil WAN integrado. A [configuração de infraestrutura](../docs/instalacao.md#endereços-da-infraestrutura) deve corresponder ao ambiente autorizado.

## Transporte e permissões

| Comando | Transporte | Acesso |
|---|---|---|
| `./start.sh --public` | Ngrok | Portal aberto a quem alcançar a URL. Consulta do estado do Runner, sem comandos de laboratório. |
| `./start.sh --public-direct` | HTTPS direto | Demonstração com controles restritos ao operador identificado por cookie. |
| `./start.sh --public --public-lab` | Ngrok | Autenticação HTTP Basic e acesso aos comandos e ao histórico do laboratório. |
| `./start.sh --public-direct --public-lab` | HTTPS direto | Autenticação HTTP Basic e acesso ao laboratório. |

Sem `--public-lab`, a configuração gerada desativa a autenticação Basic. Conhecer a URL basta para acessar a interface pública. No modo com laboratório, o programa exibe o usuário e uma senha temporária. Quem recebe essas credenciais pode alterar o estado compartilhado, iniciar comandos do Runner e interromper execuções. O acesso deve se limitar aos participantes autorizados.

## Configuração do gateway

Os dois transportes exigem Nginx e OpenSSL no WSL. Para o túnel, o agente Linux do [Ngrok](https://ngrok.com/download) deve estar configurado na conta do operador. O programa solicita a URL HTTPS do domínio ou lê `MINICDN_PUBLIC_URL`. O gateway local usa `127.0.0.1:18090` por padrão. A variável `MINICDN_PUBLIC_PORT` permite alterar essa porta.

No modo direto, a URL externa tem a forma `https://minicdn.example.invalid:18443`. O Nginx escuta em `127.0.0.1:18091` com TLS. O acesso externo depende do encaminhamento de rede da instalação. O certificado e a chave ficam em `~/.local/state/minicdn/tls/fullchain.pem` e `~/.local/state/minicdn/tls/privkey.pem`.

A demonstração direta sem laboratório exige um segredo local de 48 caracteres hexadecimais minúsculos em `~/.minicdn-operator`. A rota privada do operador define um cookie Secure e HttpOnly. A rota `/sair-operador` o remove. O endereço privado também é uma credencial. O gateway restringe comandos e recibos, e `portal/lab/api.py` limita as intervenções rápidas aceitas. Nesse perfil, os scripts da visualização de arquitetura ficam desativados.

## Limites e encerramento

O vídeo atravessa o acesso residencial e, no modo de túnel, a rede do Ngrok. Mesmo em um HIT no Edge, esse trecho influencia vazão, latência e adaptação de qualidade. As medições da apresentação ficam separadas das campanhas experimentais.

`./start.sh` sem parâmetros encerra o acesso público e mantém a operação local. `./stop.sh` encerra o acesso remoto antes da plataforma. Uma falha no transporte pode deixar os componentes locais ativos.

Os arquivos de sessão e os logs ficam em `$MINICDN_WORKSPACE/public-access`, por padrão `~/.local/state/minicdn/platform-wan/public-access`. Os registros de diagnóstico incluem `supervisor.log`, `nginx.log` e, quando aplicável, `ngrok.log`. Essa pasta contém material privado.

Os procedimentos isolados documentados usam serviços simulados nas portas de loopback 8090, 18090, 47080, 47089, 47181 e 47182.

~~~bash
python3 -B tests/public-gateway-smoke.py
node --test tests/public-access.test.mjs
~~~

Esses procedimentos não comprovam a conectividade externa, o túnel ou a reprodução completa na rede da instituição.
