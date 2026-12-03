# Como contribuir

A fonte da verdade do projeto é [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md). Mudou uma decisão,
rota, tabela, status ou variável? Atualize o documento **no mesmo PR**.

## Git Flow

| Branch | Sai de | Volta para | Para quê |
|---|---|---|---|
| `main` | — | — | Produção. Cada merge aqui é publicado no Render. Ninguém faz commit direto |
| `develop` | `main` | — | Integração. Recebe todos os PRs de funcionalidade |
| `feature/<nome>` | `develop` | `develop` | Uma funcionalidade por branch (ex.: `feature/fila-prioridade`) |
| `release/<versão>` | `develop` | `main` **e** `develop` | Preparar uma versão: só ajustes finais, versão e notas |
| `hotfix/<nome>` | `main` | `main` **e** `develop` | Correção urgente em produção |

Regras:

- Os PRs são abertos e mesclados pelo dono do repositório no GitHub. Ninguém mais (nem ferramentas
  automáticas, como o Claude Code) abre PR com `gh pr create` ou faz merge: o trabalho termina no push da branch.
- Nunca abra PR de `feature/*` para `main`.
- A release sai de `develop` para `main`: `git checkout -b release/1.0.0 develop`, ajustes, versão no
  `backend/pyproject.toml`, no `frontend/package.json` e em `VERSAO` (`backend/app/main.py`; há um teste que
  confere as três), entrada nova no `CHANGELOG.md`, PR para `main` (merge com **"Create a merge commit"**, não
  squash), tag `v1.0.0` depois do merge, PR `main` → `develop` para trazer o merge de volta e, por fim, a
  Release no GitHub com o texto do `CHANGELOG.md`.
- O merge na `main` publica no Render sozinho (`autoDeployTrigger: checksPass` no `render.yaml`).
- A branch padrão do repositório é `develop`; releases para `main` são abertas escolhendo `main` como base.
- O CI precisa estar verde para fazer merge. Os checks obrigatórios têm estes nomes exatos (são os nomes
  dos jobs em `.github/workflows/ci.yml`, e é assim que o GitHub os identifica):
  - `Backend (ruff + pytest)`
  - `Frontend (lint, typecheck, testes, build)`
  - `Docker (build sem push)`
- Antes de abrir um PR com mudança no frontend, rode `npm run ci:linux` para testar no mesmo Linux do
  GitHub Actions. O script (`frontend/scripts/ci-linux.mjs`) usa o Docker e lê a versão do Node do
  `ci.yml`; funciona no cmd, no PowerShell e no bash, e não mexe no `node_modules` nem no `dist` locais.
- Só faça o merge com os 3 checks verdes. O workflow **Reiniciar demonstração** não é check de PR: ele roda
  agendado e recria os dados do site publicado.
- Testes que simulam a API devem refletir o servidor real depois de ações que mudam o estado (ex.:
  logout), para não depender da velocidade da máquina.
- A partir da 1.0.0 o repositório é público: a `main` e a `develop` ficam protegidas por ruleset (PR obrigatório
  e os 3 checks acima). Nunca faça push direto na `main`.
- Repositório público: nada de dado pessoal real em teste, documentação ou print (e-mails `@exemplo.com` ou
  `@demo.invalid`, celulares `(81) 90000-00xx`), e nenhum segredo no código (os do deploy ficam no painel do
  Render e nos secrets do GitHub).
- A ordem das funcionalidades está na seção 18 do `docs/ARQUITETURA.md`.

## Quando precisa de PR

| Tipo de mudança | Caminho |
|---|---|
| Funcionalidade ou código (tabelas, rotas, regras, telas) | `feature/*` → PR → `develop` |
| CI, Docker e deploy | `ci/*` ou `chore/*` → PR → `develop` |
| Release | PR `develop` → `main` |
| Documentação e ajustes pequenos sem lógica (`docs/`, README, textos em `config/*.json` e `config/*.txt`, erros de digitação) | Commit direto na `develop` |

**Nunca faça commit direto na `main`.**

## Commits

Formato `tipo: descrição`, em português, no imperativo e sem ponto final:

| Tipo | Quando |
|---|---|
| `feat` | Funcionalidade nova |
| `fix` | Correção de bug |
| `docs` | Só documentação |
| `test` | Só testes |
| `refactor` | Mudança de código sem mudar comportamento |
| `chore` | Dependências, configuração, tarefas de manutenção |
| `ci` | GitHub Actions, Docker |

Exemplos: `feat: adiciona POST /fila/proximo`, `fix: corrige a virada do dia no relatório`.

## Antes de abrir o PR

```bash
# backend (com o PostgreSQL do compose no ar: docker compose up -d db)
cd backend
uv run ruff check .
uv run ruff format --check .
uv run pytest

# frontend
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
npm run ci:linux   # o mesmo, no Linux do CI (precisa do Docker Desktop aberto)
```

E siga o checklist do modelo de PR (`.github/pull_request_template.md`).

## Convenções do código

- **Banco:** PostgreSQL. Só migração nova (`app/core/migracoes.py`); uma migração aplicada nunca é editada, e cada
  uma roda numa transação. SQL sempre parametrizado com `%s` (psycopg); nunca f-string com valor do usuário.
  Escrita que confere vaga ou unicidade antes de gravar usa `transacao_imediata` (advisory lock). Nome de pessoa
  ordena com `ORDEM_POR_NOME` (`COLLATE "pt-BR-x-icu"`).
- **Testes do backend:** rodam contra um PostgreSQL local (`DATABASE_URL_TESTE`, padrão o do compose). Nunca
  aponte para o Neon: o conftest recusa host remoto.
- **Datas:** `TIMESTAMPTZ` em UTC (a API devolve ISO com `+00:00`); exibidas em America/Recife. **Dinheiro:** centavos (`INTEGER`).
- **Rotas:** toda rota nova de `/api/v1` usa `exigir_papel(...)` ou entra em `ROTAS_PUBLICAS` (há um teste).
- **Erros:** `raise ErroApp(status, "codigo_estavel", "Mensagem para a tela")`.
- **Regras puras** (fila, previsão, mensagens) não importam FastAPI nem leem o relógio: o "agora" vem por parâmetro.
- **Front:** só tokens semânticos do Tailwind (`bg-primary`, `text-muted-foreground`), nunca cor em hex
  no componente; alvo de toque com no mínimo 44×44 px; conferir em 360 px e 1280 px.
