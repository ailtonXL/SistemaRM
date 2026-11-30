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
| carla@empresa.com.br | Aprovador | Manutenção | gestora de Manutenção |
| diego@empresa.com.br | Aprovador | Administrativo | gestor de Produção, Administrativo e Almoxarifado |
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
- **Numeração** automática `RM-AAAA-NNNN`, sequencial por ano e segura contra concorrência.
- **Visibilidade:** todos veem as RMs do próprio setor e as que criaram; aprovadores também veem as dos
  setores que gerem; almoxarifado vê todas as aprovadas.
- **Aprovação:** só o gestor do setor da RM decide; ninguém aprova a própria RM (se o solicitante for o
  gestor, a RM fica pendente com um alerta no histórico). Reprovação exige justificativa.
- **Token:** `secrets.token_urlsafe(32)`, guardado só como hash SHA-256, uso único, expira em
  `TOKEN_VALIDADE_HORAS` (48 h) e é invalidado se a RM for decidida pelo sistema.
- **Auditoria:** criação, e-mails, falhas e decisões ficam em `historico_requisicao`, exibido na gaveta de detalhes.
- **CSRF:** cookies `SameSite=Lax` + escrita na API só aceita `application/json`.

## API

| Método | Rota | Acesso |
|---|---|---|
| POST | `/api/auth/login` · `/api/auth/logout` | público |
| GET | `/api/auth/me` · `/api/setores` | logado |
| POST | `/api/rms` | solicitante, aprovador |
| GET | `/api/rms?status=&numero=&de=&ate=&setor_id=` | logado (conforme visibilidade) |
| GET | `/api/rms/:id` | logado (conforme visibilidade) |
| GET | `/api/rms/fila` | aprovador |
| PATCH | `/api/rms/:id/aprovar` · `/api/rms/:id/reprovar` `{motivo}` | gestor do setor |
| GET | `/api/token/:token` | link do e-mail |
| POST | `/api/token/:token/aprovar` · `/reprovar` `{motivo}` | link do e-mail |

## Estrutura

```
rm_app/
  __init__.py        fábrica Flask, segurança, rotas do front
  config.py          leitura do .env
  db.py              conexão SQLite, transações e migrations
  migrations/        001_inicial.sql (tabelas do ERD + histórico e sequência)
  auth.py            login, sessão, perfis
  rms.py             API de requisições
  tokens.py          aprovação via link do e-mail
  servicos.py        regras de negócio, numeração, tokens, notificações
  emails.py          SMTP ou caixa de saída local
  cli.py             seed-demo, criar-setor, criar-usuario
  templates/email/   e-mails HTML responsivos
  static/            index.html, app.js, styles.css
tests/test_fluxo.py
```
