## O que muda

<!-- Uma ou duas frases. Qual funcionalidade da ordem em docs/ARQUITETURA.md este PR entrega? -->

## Como testar

<!-- Passos para conferir à mão, além do CI. -->

1.

## Checklist

- [ ] O PR aponta para `develop` (ou é um `release/*` / `hotfix/*` para `main`)
- [ ] Commits no formato `tipo: descrição` (feat, fix, docs, test, refactor, chore, ci)
- [ ] Testes novos ou ajustados para o que mudou
- [ ] `docs/ARQUITETURA.md` atualizado se uma decisão, rota, tabela ou variável mudou
- [ ] Rotas novas de `/api/v1` protegidas por `exigir_papel(...)` (ou listadas como públicas)
- [ ] Migração nova em vez de editar uma já aplicada
- [ ] Telas conferidas em 360 px e 1280 px, com foco visível e sem erro no console
- [ ] Sem segredos no código (`.env` fora do commit)
