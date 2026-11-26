# lavajato-inteligente

Sistema de **agendamento e fila do dia** para lava-jato, com três perfis:

- **Cliente:** agenda data, horário e tipo de lavagem, remarca ou cancela, e acompanha a posição na fila, o
  horário previsto e o chat do bot.
- **Operador:** faz o check-in, cadastra o cliente de balcão e move cada carro de "aguardando" até "entregue".
- **Admin (dono):** vê tudo ao vivo, o histórico de mudanças, as finanças, e configura tipos de lavagem,
  vagas, prioridade, previsão, avisos de WhatsApp e a equipe.

A fila dá prioridade a clientes novos sem deixar os antigos esperando demais. Os avisos chegam em tempo
real (SSE) e por WhatsApp.

> **Estado atual:** estrutura inicial. Ainda não há regra de negócio; a ordem das funcionalidades está em
> [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md#18-git-flow-e-ordem-das-funcionalidades).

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
- [`docs/PLANO-REFERENCIA.md`](docs/PLANO-REFERENCIA.md): plano do projeto antigo (só referência)

## Configuração

```bash
copy .env.example .env      # no Linux/macOS: cp .env.example .env
```

Sem nada preenchido, a API usa um SQLite local em `backend/data/lavajato.db`, criado na primeira subida.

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
