# lavajato-inteligente

Sistema de **agendamento e fila do dia** para lava-jato, com três perfis:

- **Cliente:** agenda data, horário e tipo de lavagem, remarca ou cancela, e acompanha a posição na fila, o
  horário previsto e o chat do bot.
- **Operador:** faz o check-in, cadastra o cliente de balcão e move cada carro de "aguardando" até "entregue".
- **Admin (dono):** vê tudo ao vivo, o histórico de mudanças, as finanças, e configura tipos de lavagem,
  vagas, prioridade, previsão, avisos de WhatsApp e a equipe.

A fila dá prioridade a clientes novos sem deixar os antigos esperando demais. Os avisos chegam em tempo
real (SSE) e por WhatsApp.

### O que já funciona

- Contas e perfis (cliente, operador, admin), com senha provisória e redefinição pelo admin.
- Agendamento com horários e vagas, remarcar e cancelar; check-in, cliente de balcão e não compareceu.
- Fila com prioridade para clientes novos; o N ("a cada N novos, 1 antigo") é configurável pelo admin.
- Tempo previsto, tempo real (SSE), chat do bot com a chave PIX e entrega com forma de pagamento.
- Avisos por WhatsApp (modo console ou Cloud API) e página pública de acompanhamento.
- **Finanças** no painel do admin: faturamento, atendimentos e ticket médio por período (até 31 dias),
  gráfico por dia, divisão por tipo de lavagem, forma de pagamento e operador, e os tempos de espera,
  lavagem e permanência (mediana e média).
- Ainda não: as abas Ao vivo e Histórico do admin e a gestão da equipe e dos tipos de lavagem pela tela.

A ordem das funcionalidades está em
[`docs/ARQUITETURA.md`](docs/ARQUITETURA.md#18-git-flow-e-ordem-das-funcionalidades).

## Stack

| Parte | Tecnologias |
|---|---|
| Front | React, TypeScript (strict), Vite, Tailwind CSS, shadcn/ui, React Router, TanStack Query, ESLint, Vitest |
| Back | Python 3.14, FastAPI, uv, pytest, ruff |
| Banco | SQLite local, Turso em produção, migrações versionadas |
| Tempo real e avisos | SSE e WhatsApp Cloud API |
| Entrega | Docker multi-stage, docker-compose, GitHub Actions, Render |

A API fica em `/api/v1` e a documentação interativa em `/docs`.

## Documentos

- [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md): fonte da verdade (decisões, modelo de dados, rotas × papéis, telas)
- [`CONTRIBUTING.md`](CONTRIBUTING.md): Git Flow, commits e checklist
- [`docs/WHATSAPP.md`](docs/WHATSAPP.md): avisos por WhatsApp, modo console e como ativar o envio real
- [`docs/PLANO-REFERENCIA.md`](docs/PLANO-REFERENCIA.md): plano do projeto antigo (só referência)

## Configuração

```bash
copy .env.example .env      # no Linux/macOS: cp .env.example .env
```

Sem nada preenchido, a API usa um SQLite local em `backend/data/lavajato.db`, criado na primeira subida.

## Avisos por WhatsApp

Os avisos de início e de conclusão da lavagem saem pela **WhatsApp Cloud API** (oficial da Meta), com um botão que
abre a página pública de acompanhamento do pedido (`/acompanhar/{token}`).

O envio real exige a **verificação empresarial da Meta**: sem ela, até a conta de teste pode ser bloqueada com o
erro **131031** (*Business Account locked*). Por isso o projeto roda em **modo console por padrão**
(`WHATSAPP_ATIVO=false`): os avisos vão só para o log da API, ficam como "registrada" e o operador manda cada um
pelo botão **Enviar pelo WhatsApp** (`wa.me` com o texto e o link prontos), só para clientes que autorizaram.

Com a empresa verificada e os templates aprovados, ative o envio real no `.env`:

```dotenv
WHATSAPP_ATIVO=true
WHATSAPP_TOKEN=...
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_SEGREDO_APP=...
WHATSAPP_TOKEN_VERIFICACAO=...
URL_SITE=https://seu-dominio
```

Faltando qualquer uma, a API não sobe e o log diz qual. O passo a passo (app na Meta, número de teste, templates,
webhook e teste local com cloudflared ou ngrok) está em [`docs/WHATSAPP.md`](docs/WHATSAPP.md).

## Rodar com Docker (recomendado)

Pré-requisito: Docker Desktop.

```bash
docker compose up --build
```

| Endereço | O quê |
|---|---|
| http://localhost:5173 | Front (Vite, com recarga automática) |
| http://localhost:8000/docs | Documentação da API |
| http://localhost:8000/api/v1/health | Saúde da API |

O código de `backend/` e `frontend/` é montado nos contêineres: salvar um arquivo recarrega o serviço.
Para parar: `Ctrl+C` e depois `docker compose down`.

### Imagem de produção

```bash
docker build -t lavajato-inteligente .
docker run --rm -p 8000:8000 lavajato-inteligente
```

Abra http://localhost:8000: a mesma porta entrega o React e a API. A porta vem da variável `PORT` (padrão 8000).

## Rodar sem Docker

Pré-requisitos: [uv](https://docs.astral.sh/uv/) e Node.js 24.

Em um terminal, a API:

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Em outro terminal, o front:

```bash
cd frontend
npm install
npm run dev
```

Abra http://localhost:5173. O Vite encaminha `/api` para `http://127.0.0.1:8000`, então o navegador vê
uma origem só (o cookie de sessão funciona igual à produção).

## Testes e qualidade

Backend:

```bash
cd backend
uv run pytest                 # testes
uv run ruff check .           # lint
uv run ruff format --check .  # formatação (sem --check para corrigir)
```

Frontend:

```bash
cd frontend
npm test                      # Vitest
npm run lint                  # ESLint
npm run typecheck             # TypeScript
npm run build                 # build de produção
```

O GitHub Actions roda tudo isso, mais o build da imagem Docker, em cada PR e em cada push para `main` e `develop`.
