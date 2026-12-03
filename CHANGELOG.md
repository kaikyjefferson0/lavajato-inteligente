# Changelog

Todas as mudanças relevantes do projeto. Formato baseado em
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e versões em
[Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.1.0] - 2026-12-03

### Adicionado

- **Admin > Ao vivo:** o que está acontecendo agora, sem precisar abrir a operação: indicadores do dia (fila,
  vagas ocupadas, prontos, quem ainda vai chegar, entregas, faturamento e espera típica), as vagas com o tempo
  de lavagem e o término previsto, a fila na ordem com o motivo, os prontos com o valor a cobrar e os agendados
  que faltam chegar. Atualiza sozinho pelo tempo real que o operador já usa.
- **Admin > Histórico:** atendimentos de até 31 dias com filtros (status, tipo, operador, busca por placa ou
  nome) e paginação, a **linha do tempo** de cada atendimento (quem fez cada etapa, os desfazer e os avisos do
  WhatsApp), as **mudanças de configuração** (quem mudou o quê e quando) e os **avisos do WhatsApp** com o status
  e o motivo de cada falha.
- API (só admin): `GET /historico/atendimentos`, `GET /historico/atendimentos/{id}`, `GET /historico/configuracoes`
  e `GET /historico/notificacoes`.
- A aba do painel do administrador fica na URL (`/admin?aba=historico`): recarregar ou mandar o link abre a mesma
  aba.
- **Demonstração:** o reinício diário grava também os avisos das entregas passadas e alguns ajustes de
  configuração ao longo das semanas, para o Histórico abrir com conteúdo.

### Corrigido

- **Auditoria de UX do Ao vivo e do Histórico** (360 e 1280 px): as legendas dos indicadores do Ao vivo não são
  mais cortadas com reticências em tela larga (quebram em até 2 linhas); no celular, as três abas internas do
  Histórico viram colunas iguais e "Avisos do WhatsApp" não sai mais cortada à direita; o gatilho e as opções dos
  seletores (Status, Tipo de lavagem, Operador) passam a ter 44 px de toque, alinhados com a busca.

## [1.0.1] - 2026-12-03

### Corrigido

- **Demonstração:** a conta `cliente@demo.invalid` nascia com uma lavagem na fila do dia e não conseguia agendar
  (a tela abria no acompanhamento e a API recusava um segundo pedido). Agora ela é um cliente antigo sem pedido hoje:
  abre com a última lavagem entregue e o botão "Agendar nova lavagem". A fila do dia continua a mesma.
- O aviso da demonstração no login ganhou a linha "Para testar do zero, crie sua conta na aba Criar conta", com
  link para a aba: a conta pública é uma só para todos, e quem agendar deixa o pedido para os próximos visitantes
  até o reinício.

## [1.0.0] - 2026-12-03

Primeira versão publicada: a demonstração no Render, com o banco no Neon.

### Adicionado

- **Cliente:** cadastro, agendamento por tipo de lavagem, dia e horário com vaga; remarcar e cancelar enquanto
  agendado; acompanhamento ao vivo (posição na fila, "pronto por volta de", chat com a chave PIX e o valor);
  avisos pelo WhatsApp só com autorização explícita. (#3, #4, #7)
- **Página pública de acompanhamento** `/acompanhar/{token}`, sem login, com limite por IP contra varredura. (#9)
- **Operador:** check-in, cliente de balcão, agenda do dia, fila com o motivo de cada posição, iniciar, concluir,
  entregar com a forma de pagamento e desfazer o último passo; botão "Enviar pelo WhatsApp" no modo console. (#4, #5, #8, #9)
- **Fila com prioridade configurável:** clientes novos passam na frente, com a vez de um antigo a cada N novos. (#5)
- **Tempo previsto** por simulação das vagas, com interruptor validado. (#6)
- **Tempo real (SSE)** e mensagens do bot no início, na conclusão e na entrega. (#7, #8)
- **WhatsApp Cloud API** com outbox, novas tentativas e webhook de status conferido pela assinatura; modo console
  por padrão. (#9)
- **Admin:** Finanças (faturamento, ticket médio, divisão por tipo, forma de pagamento e operador, tempos de espera
  e de lavagem) e Configurações (vagas, previsão, prioridade, PIX e avisos). (#10)
- **Modo demonstração** (`DEMO=true`): o login mostra as contas públicas (admin, operador e cliente
  `@demo.invalid`) com um botão para entrar em cada uma; os dados fictícios são recriados todo dia pelo
  workflow "Reiniciar demonstração"; ficam bloqueados redefinir a senha de outra pessoa, desativar contas e trocar
  a senha das contas públicas.
- **Deploy:** `render.yaml` (Blueprint: Docker, plano free, região Virginia, health check em `/api/v1/health` e
  deploy só com os checks verdes).
- **Cabeçalhos de segurança** em toda resposta (`X-Content-Type-Options`, `X-Frame-Options`,
  `frame-ancestors 'none'`, `Referrer-Policy`, `Permissions-Policy`) e HSTS em produção.

### Alterado

- Banco: do SQLite/Turso para o **PostgreSQL 18** (psycopg 3 com pool; Neon em produção), com migrações próprias,
  advisory lock nas escritas que conferem vaga e testes contra um PostgreSQL real. (#11)
- Com `AMBIENTE=producao`, a API não sobe com `URL_SITE` em `http://` ou apontando para `localhost`; vazia, usa a
  `RENDER_EXTERNAL_URL`.

### Corrigido

- O IP do cliente (limite de login e da página de acompanhamento) passa a vir da direita do `X-Forwarded-For`
  (`PROXIES_CONFIAVEIS`): antes, a entrada mais à esquerda, que o próprio cliente pode inventar, permitia escapar
  do limite.
- O "·" que separa os dados não abre mais a linha nova quando ela quebra no celular (resumo do agendamento e
  cartões do operador).

[1.1.0]: https://github.com/kaikyjefferson0/lavajato-inteligente/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/kaikyjefferson0/lavajato-inteligente/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/kaikyjefferson0/lavajato-inteligente/releases/tag/v1.0.0
