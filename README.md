# Sistema de Requisição de Materiais (RM)

Sistema web interno para solicitar, acompanhar e aprovar requisições de materiais,
com aprovação pelo e-mail corporativo (link com token único de 48 h).

**Stack:** Python 3.11+ · Flask · SQLite · HTML/CSS/JS puro (sem build).

## Como rodar

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # ajuste SECRET_KEY, domínio e SMTP
flask --app rm_app seed-demo                         # dados de demonstração (opcional)
flask --app rm_app run                               # http://localhost:5000
```

As migrations são aplicadas automaticamente ao iniciar.

Logins de demonstração (senha `Rm@12345`):

| Usuário | Perfil | Setor | Observação |
|---|---|---|---|
| ana@empresa.com.br | Solicitante | Manutenção | |
| bruno@empresa.com.br | Solicitante | Produção | |
| carla@empresa.com.br | Aprovador | Manutenção | recebe os e-mails de Manutenção |
| diego@empresa.com.br | Aprovador | Administrativo | recebe os e-mails dos demais setores |
| elisa@empresa.com.br | Almoxarifado | Almoxarifado | vê só RMs aprovadas (fase 2) |

### E-mail

- **Com `SMTP_HOST`** preenchido, envia pelo SMTP corporativo (STARTTLS ou SSL).
- **Sem `SMTP_HOST`** (desenvolvimento), cada e-mail vira um arquivo `.eml` em `instance/outbox/`,
  que pode ser aberto no Outlook/Thunderbird para testar o link de aprovação.
- Falha no envio não impede a criação/decisão da RM; ela fica registrada no histórico como "Falha no e-mail".

### Cadastro real

```bash
flask --app rm_app criar-setor --nome "Manutenção" --centro-custo CC-1010
flask --app rm_app criar-usuario --nome "Carla Mendes" --email carla@suaempresa.com.br \
      --perfil aprovador --setor "Manutenção" --gestor-de "Manutenção"
```

### Produção

```bash
pip install waitress   # ou gunicorn no Linux
waitress-serve --port 8000 wsgi:app
```

Use HTTPS, `SESSION_COOKIE_SECURE=true`, uma `SECRET_KEY` forte e `APP_BASE_URL` com o endereço público.

## Testes

```bash
python -m pytest -q
```

Cobrem o fluxo completo (criação → e-mail → link → status → e-mail de retorno) e os cenários de
segurança do checklist: token expirado, token já utilizado, token invalidado após decisão pelo sistema,
acesso não autorizado entre setores e perfis, e decisão duplicada.

## Regras implementadas

- **Login** apenas com domínios listados em `ALLOWED_EMAIL_DOMAINS`; senhas com hash (werkzeug/scrypt).
- **Numeração** automática `RM-AAAA-NNNN`, sequencial por ano e segura contra concorrência. O solicitante
  pode informar outro número ao criar (até 30 letras, números, `-`, `/` ou `.`); a numeração automática
  pula números já usados.
- **Alterar número:** o solicitante corrige o número da própria RM enquanto está pendente; Aprovadores
  corrigem o de qualquer RM. Números repetidos são recusados e cada troca fica no histórico.
- **Visibilidade:** solicitantes veem as RMs do próprio setor e as que criaram; aprovadores veem todas;
  almoxarifado vê todas as aprovadas.
- **Aprovação:** somente usuários com cargo **Aprovador** decidem, em qualquer setor; ninguém aprova a
  própria RM. Reprovação exige justificativa.
- **E-mail de aprovação:** vai para o gestor do setor (se for Aprovador e não for o solicitante); se não
  houver, vai para todos os Aprovadores. O link deixa de valer se o usuário perder o cargo de Aprovador.
- **Formulário em papel:** a RM guarda os campos da folha Oxbow (tipo RM/SC, Nº OS, Nº PO,
  aplicação/patrimônio, setor da planta, máquina/veículo e equipamento — listas da folha já cadastradas).
  Quando a RM é **aprovada**, o formulário é gerado em PDF, preenchido e com o número da RM, para baixar
  no sistema e anexado ao e-mail enviado ao solicitante. Mais de 10 itens geram folhas adicionais.
  Antes da aprovação (ou se negada) o download é bloqueado.
- **Acompanhamento:** quadro com as RMs por cor — branco = em revisão, vermelho = negada, verde = aprovada
  (com botão para baixar o PDF). Atualiza sozinho a cada 30 segundos.
- **Itens:** código (só números, até 10 dígitos), descrição, quantidade e unidade são obrigatórios;
  finalidade é opcional.
- **Token:** `secrets.token_urlsafe(32)`, guardado só como hash SHA-256, uso único, expira em
  `TOKEN_VALIDADE_HORAS` (48 h) e é invalidado se a RM for decidida pelo sistema.
- **Auditoria:** criação, e-mails, falhas e decisões ficam em `historico_requisicao`, exibido na gaveta de detalhes.
- **CSRF:** cookies `SameSite=Lax` + escrita na API só aceita `application/json`.

## API

| Método | Rota | Acesso |
|---|---|---|
| POST | `/api/auth/login` · `/api/auth/logout` | público |
| GET | `/api/auth/me` · `/api/setores` | logado |
| POST | `/api/rms` `{numero?, setor_id, ...}` | solicitante, aprovador |
| GET | `/api/rms?status=&numero=&de=&ate=&setor_id=` | logado (conforme visibilidade) |
| GET | `/api/rms/:id` | logado (conforme visibilidade) |
| GET | `/api/rms/fila` | aprovador |
| GET | `/api/rms/:id/pdf` (`?ver=1` abre no navegador) | quem vê a RM; só aprovada |
| GET | `/api/catalogos` | logado |
| GET | `/api/rms/proximo-numero` | solicitante, aprovador |
| PATCH | `/api/rms/:id/numero` `{numero}` | solicitante (própria, pendente), aprovador |
| PATCH | `/api/rms/:id/aprovar` · `/api/rms/:id/reprovar` `{motivo}` | cargo Aprovador |
| GET | `/api/token/:token` | link do e-mail |
| POST | `/api/token/:token/aprovar` · `/reprovar` `{motivo}` | link do e-mail |

## Estrutura

```
rm_app/
  __init__.py        fábrica Flask, segurança, rotas do front
  config.py          leitura do .env
  db.py              conexão SQLite, transações e migrations
  migrations/        001_inicial.sql (tabelas do ERD) · 002_formulario_papel.sql (campos e listas da folha)
  auth.py            login, sessão, perfis
  rms.py             API de requisições
  tokens.py          aprovação via link do e-mail
  servicos.py        regras de negócio, numeração, tokens, notificações
  emails.py          SMTP ou caixa de saída local
  pdf.py             formulário Oxbow em PDF (reportlab)
  cli.py             seed-demo, criar-setor, criar-usuario
  templates/email/   e-mails HTML responsivos
  static/            index.html, app.js, styles.css
tests/test_fluxo.py
```
