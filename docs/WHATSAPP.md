# Avisos por WhatsApp

Guia de configuração dos avisos pela **WhatsApp Cloud API** (oficial da Meta) e da página pública de
acompanhamento do pedido. As regras completas estão em [`ARQUITETURA.md`](ARQUITETURA.md#12-notificações-chat-whatsapp-e-console).

## Antes de tudo: modo console e verificação da empresa

O envio real pela Cloud API **exige a verificação empresarial da Meta** (verificação do negócio no
Gerenciador de Negócios). Sem ela, a conta pode ser bloqueada a qualquer momento: **até a conta de
teste** pode passar a responder o erro **131031** (*Business Account locked*) enquanto a empresa não
for verificada.

Por isso o projeto roda em **modo console por padrão** (`WHATSAPP_ATIVO=false`):

- nada é enviado à Meta; cada aviso é escrito no log da API (`[WhatsApp console] lavagem_iniciada para …4388: …`);
- a notificação fica com o status **registrada**, e o card do operador mostra **"Modo teste: envie pelo botão"**
  (para ninguém achar que a mensagem chegou ao cliente);
- o operador manda o aviso pelo botão **Enviar pelo WhatsApp**, que abre o `wa.me` com o texto pronto e o link
  de acompanhamento. O botão só aparece para cliente que **autorizou** avisos pelo WhatsApp e tem celular.

Com a empresa verificada, siga [Ativar o envio real](#ativar-o-envio-real).

## O que o cliente recebe

| Aviso | Quando | Template na Meta | Padrão |
|---|---|---|---|
| Início da lavagem | O operador toca em **Iniciar lavagem** | `lavagem_iniciada` | ligado |
| Lavagem concluída | O operador toca em **Concluir** | `lavagem_concluida` | ligado |
| Agradecimento na entrega | O operador registra a **entrega** | `veiculo_entregue` | **desligado** |

O admin liga e desliga cada um em **Painel do administrador › Configurações › Avisos por WhatsApp**. O mesmo cartão
mostra o modo: **WhatsApp: conectado** ou **WhatsApp: modo teste (console)**.

Só recebe quem marcou "Quero receber avisos pelo WhatsApp" (ou, no balcão, quem autorizou o operador) e tem
celular brasileiro (DDD + 9 dígitos). Os outros ficam com a notificação **ignorada**, com o motivo.

## 1. Criar o app na Meta

1. Em [developers.facebook.com](https://developers.facebook.com/apps), **Criar app** → caso de uso
   **Outro** → tipo **Empresa**, ligado ao portfólio (Gerenciador de Negócios) do lava-jato.
2. No painel do app, adicione o produto **WhatsApp** e abra **WhatsApp › Configuração da API**.
3. Anote:
   - **Identificação do número de telefone** (*Phone number ID*) → `WHATSAPP_PHONE_NUMBER_ID`;
   - o **token de acesso**. O token temporário da tela vale 24 h e serve só para testar. Para uso contínuo, crie um
     **usuário do sistema** no Gerenciador de Negócios, dê a ele o app e a conta do WhatsApp com a permissão
     `whatsapp_business_messaging` e gere um token sem validade → `WHATSAPP_TOKEN`.
4. Em **Configurações do app › Básico**, copie a **Chave secreta do aplicativo** (*App Secret*) →
   `WHATSAPP_SEGREDO_APP`. É ela que assina os webhooks.

### Número de teste

A Meta oferece um **número de teste** junto com o app. Ele envia templates para **até 5 destinatários**, cadastrados
em **Configuração da API › Para** (cada número confirma um código recebido no próprio WhatsApp). Serve para
validar os templates e o webhook antes do número oficial. Lembre: mesmo o número de teste pode ser bloqueado com o
131031 enquanto a empresa não for verificada.

## 2. Templates (categoria Utilidade, idioma Português do Brasil)

Mensagens iniciadas pela empresa só podem usar **templates aprovados**. Crie os três em
**Gerenciador do WhatsApp › Modelos de mensagem**, categoria **Utilidade**, idioma **Português (BR)**
(`WHATSAPP_IDIOMA=pt_BR`). Os nomes precisam ser exatamente estes.

### `lavagem_iniciada`

Corpo:

```text
Olá, {{1}}! Começamos a lavagem do seu {{2}}. Serviço: {{3}}. Se quiser adiantar o pagamento: {{4}}. Avisaremos assim que estiver pronto!
```

| Variável | Conteúdo | Exemplo para a Meta |
|---|---|---|
| `{{1}}` | Primeiro nome do cliente | `Ana` |
| `{{2}}` | Veículo (modelo e placa) | `Onix (ABC1D23)` |
| `{{3}}` | Tipo de lavagem | `Lavagem completa` |
| `{{4}}` | `chave PIX <chave>` quando o admin cadastrou a chave; senão `é só pagar na retirada, no balcão` | `chave PIX (81) 98888-7777` |

Botão: **Visitar site**, texto `Acompanhar pedido`, URL **dinâmica**:

```text
https://SEU-DOMINIO/acompanhar/{{1}}
```

O `{{1}}` do botão recebe o **token de acompanhamento** do atendimento (exemplo para a Meta: `gR1fA8krMN24BCAV47TZUA`).

### `lavagem_concluida`

Corpo:

```text
Olá, {{1}}! Seu {{2}} está pronto. Serviço: {{3}}, concluído às {{4}}. Pode vir buscar!
```

| Variável | Conteúdo | Exemplo para a Meta |
|---|---|---|
| `{{1}}` | Primeiro nome | `Ana` |
| `{{2}}` | Veículo | `Onix (ABC1D23)` |
| `{{3}}` | Tipo de lavagem | `Lavagem completa` |
| `{{4}}` | Hora da conclusão (HH:MM, horário de Recife) | `14:35` |

Botão: o mesmo **Visitar site** com URL dinâmica `https://SEU-DOMINIO/acompanhar/{{1}}`.

### `veiculo_entregue` (opcional, desligado por padrão)

Corpo:

```text
Olá, {{1}}! Seu {{2}} foi entregue. Serviço: {{3}}. Chegada: {{4}}. Entrega: {{5}}. Obrigado pela preferência e volte sempre!
```

`{{1}}` primeiro nome, `{{2}}` veículo, `{{3}}` tipo de lavagem, `{{4}}` e `{{5}}` data e hora de chegada e de
entrega (`10/03/2027 - 09:00`). Sem botão: o link de acompanhamento expira 24 h depois da entrega.

### O domínio do botão

A URL do botão é **fixa no template** e só o final (o token) muda. O domínio precisa ser **o mesmo de `URL_SITE`**
no deploy: o link mandado no `wa.me` (modo console) é montado com `URL_SITE`, e o do botão com o que está aprovado
na Meta. Trocou o domínio? Edite o botão dos dois templates e espere a nova aprovação.

### Os textos do modo console e do `wa.me`

No modo console (e no botão de reserva do operador) o texto vem de [`config/mensagens-bot.json`](../config/mensagens-bot.json),
o mesmo do chat do cliente, com a URL completa de acompanhamento no próprio texto (`{link}`). Sem chave PIX, a frase
do PIX some da mensagem. Se mudar o texto de um template na Meta, ajuste também o arquivo: quando os dois
divergirem, o cliente recebe pelo WhatsApp o que a Meta aprovou.

## 3. Variáveis de ambiente

No `.env` (copiado de `.env.example`; o `.env` está no `.gitignore` e nunca vai para o Git). Em produção, no
painel do Render.

| Variável | Para quê | Padrão |
|---|---|---|
| `WHATSAPP_ATIVO` | `false` = modo console; `true` = envio real | `false` |
| `WHATSAPP_TOKEN` | Token de acesso (nunca vai para o log) | vazio |
| `WHATSAPP_PHONE_NUMBER_ID` | Identificação do número de telefone | vazio |
| `WHATSAPP_SEGREDO_APP` | App Secret: confere a assinatura dos webhooks | vazio |
| `WHATSAPP_TOKEN_VERIFICACAO` | Texto que você inventa e repete no painel da Meta | vazio |
| `WHATSAPP_VERSAO_API` | Versão da Graph API | `v25.0` |
| `WHATSAPP_IDIOMA` | Idioma dos templates | `pt_BR` |
| `URL_SITE` | Endereço público do site; o link é `{URL_SITE}/acompanhar/{token}` | `http://localhost:5173` |

Com `WHATSAPP_ATIVO=true`, **a API não sobe** se faltar `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`,
`WHATSAPP_SEGREDO_APP`, `WHATSAPP_TOKEN_VERIFICACAO` ou `URL_SITE`; o log diz o nome de cada uma. O
`docker-compose.yml` passa o `.env` inteiro para o serviço `api`.

## 4. Webhook de status

A Meta avisa quando a mensagem foi enviada, entregue, lida ou falhou. O card do operador mostra isso ao vivo:
relógio (enviando), ✓ (enviado), ✓✓ (entregue), ✓✓ azul (lido) e ⚠ (não enviado, com o motivo), sempre com texto.

1. Em **WhatsApp › Configuração**, **Webhook › Editar**:
   - **URL de retorno de chamada**: `https://SEU-DOMINIO/api/v1/webhooks/whatsapp`
   - **Token de verificação**: o mesmo valor de `WHATSAPP_TOKEN_VERIFICACAO`
2. A Meta chama `GET /api/v1/webhooks/whatsapp` com `hub.mode`, `hub.verify_token` e `hub.challenge`; a API
   devolve o desafio se o token conferir (senão, 403).
3. Em **Campos do webhook**, assine **messages**.

Cada `POST` da Meta vem com `X-Hub-Signature-256` (HMAC-SHA256 do corpo com o App Secret). Assinatura ausente ou
errada → **401**, e nada muda. O mesmo evento duas vezes, ou um "entregue" atrasado depois do "lido", não faz o
status voltar.

### Testar o webhook no computador

A Meta precisa de uma URL pública com HTTPS. Com a API rodando na porta 8000:

```bash
# Cloudflare Tunnel (sem conta, URL nova a cada execução)
cloudflared tunnel --url http://localhost:8000

# ou ngrok (precisa de conta gratuita)
ngrok http 8000
```

Use o endereço que aparecer (`https://xxxx.trycloudflare.com` ou `https://xxxx.ngrok-free.app`) na URL de retorno:
`https://xxxx.trycloudflare.com/api/v1/webhooks/whatsapp`. Para o botão dos templates abrir a página certa no
teste, aponte também `URL_SITE` para o endereço público do front (ou rode `npm run build` e use a própria API, que
serve o front na mesma porta).

## 5. Ativar o envio real

Com a empresa **verificada** na Meta e os templates **aprovados**:

1. Preencha no `.env` (ou no Render):

   ```dotenv
   WHATSAPP_ATIVO=true
   WHATSAPP_TOKEN=<token do usuário do sistema>
   WHATSAPP_PHONE_NUMBER_ID=<identificação do número>
   WHATSAPP_SEGREDO_APP=<chave secreta do app>
   WHATSAPP_TOKEN_VERIFICACAO=<o texto cadastrado no webhook>
   WHATSAPP_VERSAO_API=v25.0
   WHATSAPP_IDIOMA=pt_BR
   URL_SITE=https://SEU-DOMINIO
   ```

2. Reinicie a API. O log mostra `WhatsApp em modo Cloud API`, e o cartão do admin passa a dizer
   **WhatsApp: conectado**.
3. Faça uma lavagem de teste com o seu próprio celular (com o consentimento marcado) e confira no card do
   operador o ✓ e depois o ✓✓.

Para voltar ao modo console, basta `WHATSAPP_ATIVO=false` e reiniciar.

## Erros comuns

| Erro | O que significa | O que fazer |
|---|---|---|
| **131031** | Conta do WhatsApp Business bloqueada. Comum enquanto a empresa não é verificada, mesmo no número de teste | Verifique a empresa na Meta; enquanto isso, `WHATSAPP_ATIVO=false`. O card mostra "Conta do WhatsApp Business bloqueada: verifique a empresa na Meta" e o aviso vai ao log **uma vez**. Não há novas tentativas |
| 132001 | Template não existe (nome ou idioma errado) | Confira o nome exato e o idioma `pt_BR` |
| 131026 | Mensagem não entregue (número sem WhatsApp, por exemplo) | O operador usa o botão "Enviar pelo WhatsApp" ou avisa no balcão |
| 131030 | Destinatário fora da lista do número de teste | Cadastre o número em **Configuração da API › Para** |
| 429, 5xx, timeout | Limite de taxa ou instabilidade da Meta | Automático: até 3 novas tentativas (2 s, 10 s, 30 s) |

## Números sem o 9

A Meta pode identificar um celular brasileiro **sem o 9 depois do DDD** (o cadastro é `5581900000042` e o
`wa_id` volta `558100000042`). A API guarda o `wa_id` que vem na resposta do envio (ou no webhook) na tabela
`whatsapp_contatos` e usa esse número nos envios seguintes. Os webhooks são casados pelo `wamid` da mensagem.

## Página pública de acompanhamento

Cada atendimento ganha um token (`secrets.token_urlsafe(16)`, 22 caracteres) no check-in ou no cadastro do balcão. A
página `/acompanhar/{token}` mostra só primeiro nome, veículo, tipo de lavagem, a linha do tempo (chegou → na fila
→ lavando → pronto → entregue), a posição e o tempo previsto, e atualiza ao vivo. Nunca mostra telefone, e-mail,
valores nem dados de outro cliente. O link expira **24 h depois da entrega** (ou do cancelamento); link inválido
ou expirado recebe o mesmo 404, e a rota tem limite por IP contra varredura de tokens.

## Fluxo: outbox → envio → webhook

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operador
    participant API as API (FastAPI)
    participant DB as Banco (notificacoes)
    participant BG as Envio em segundo plano
    participant Meta as WhatsApp Cloud API
    actor Cli as Cliente

    Op->>API: Iniciar lavagem / Concluir
    API->>DB: Muda o status E grava a notificação "pendente" (mesma transação)
    API-->>Op: 200 (sem esperar a Meta)
    API->>BG: Agenda o envio depois do commit
    alt WHATSAPP_ATIVO=false (modo console)
        BG->>DB: status "registrada" (texto no log)
        Op->>Cli: Botão "Enviar pelo WhatsApp" (wa.me com o link)
    else WHATSAPP_ATIVO=true
        BG->>Meta: POST /{phone-number-id}/messages (template + token no botão)
        alt 2xx
            Meta-->>BG: wamid + wa_id
            BG->>DB: status "enviada", guarda wamid e wa_id
        else 429 / 5xx / timeout
            BG->>Meta: até 3 novas tentativas (2 s, 10 s, 30 s)
        else 4xx (inclui 131031)
            BG->>DB: status "falhou" com o código e a mensagem
        end
        Meta->>Cli: Mensagem com o botão "Acompanhar pedido"
        Meta->>API: POST /webhooks/whatsapp (sent / delivered / read / failed)
        API->>API: Confere X-Hub-Signature-256 (401 se errada)
        API->>DB: Atualiza pelo wamid (sem voltar o status)
    end
    API-->>Op: Evento SSE: o ícone do card muda
    Cli->>API: GET /acompanhar/{token} (+ SSE do token)
```
