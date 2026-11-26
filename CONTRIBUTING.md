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

- **Todo PR de funcionalidade vai para `develop`.** Nunca abra PR de `feature/*` para `main`.
- A release sai de `develop` para `main`: `git switch -c release/1.0.0 develop`, ajustes, PR para `main`,
  tag `v1.0.0` depois do merge e merge de volta em `develop`.
- A branch padrão do repositório é `develop`; releases para `main` são abertas escolhendo `main` como base.
- O CI precisa estar verde para fazer merge. Os checks obrigatórios têm estes nomes exatos (são os nomes
  dos jobs em `.github/workflows/ci.yml`, e é assim que o GitHub os identifica):
  - `Backend (ruff + pytest)`
  - `Frontend (lint, typecheck, testes, build)`
  - `Docker (build sem push)`
- A `main` é protegida (exige PR e CI verde) quando o repositório estiver público. A `develop` aceita commit
  direto apenas de documentação e ajustes pequenos sem lógica, conforme a seção "Quando precisa de PR".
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
# backend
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
```

E siga o checklist do modelo de PR (`.github/pull_request_template.md`).

## Convenções do código

- **Banco:** só migração nova; uma migração aplicada nunca é editada. SQL sempre parametrizado (`?`).
- **Datas:** gravadas em ISO UTC; exibidas em America/Recife. **Dinheiro:** centavos (`INTEGER`).
- **Rotas:** toda rota nova de `/api/v1` usa `exigir_papel(...)` ou entra em `ROTAS_PUBLICAS` (há um teste).
- **Erros:** `raise ErroApp(status, "codigo_estavel", "Mensagem para a tela")`.
- **Regras puras** (fila, previsão, mensagens) não importam FastAPI nem leem o relógio: o "agora" vem por parâmetro.
- **Front:** só tokens semânticos do Tailwind (`bg-primary`, `text-muted-foreground`), nunca cor em hex
  no componente; alvo de toque com no mínimo 44×44 px; conferir em 360 px e 1280 px.
