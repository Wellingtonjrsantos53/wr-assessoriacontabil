# WR Contabilidade — site + admin login
- Static site: frontend/public/wr/index.html (institutional site w/ content-editor dialog, local drafts + "Baixar site atualizado"); frontend/public/wr/portal-admissional.html (ticket portal; admin view via ?visao=administrador).
- React app: /admin/login (AdminLogin.tsx). Any other React route redirects to /wr/index.html; /admin -> /admin/login.
- Auth: single admin, cookie session (httpOnly `wr_admin_session`, JWT HS256, 12h, secure). Admin upserted at backend startup from env ADMIN_USERNAME/ADMIN_PASSWORD (stored as pbkdf2 hash in `admins`). Lockout: 5 failed attempts / 15 min per username (`login_attempts`, TTL).
- API: POST /api/auth/login {username,password} -> {username} | 401 | 429; GET /api/auth/me -> {username} | 401; POST /api/auth/logout.
- Flows: footer "Área do administrador" -> if session open panel else /admin/login?next=/wr/index.html?admin=1 -> after login panel opens. Panel has "Sair" (data-testid admin-logout-button). Portal ?visao=administrador requires session, else redirects to login; "Sair" button portal-admin-logout-button.

## Clientes (Área do cliente)
- Admin panel (index.html dialog) has "Usuários" tab (#users-tab, data-testid admin-users-tab): create/edit (incl. new password)/activate-deactivate/delete clients. Fields: name*, cnpj, email, phone, username* (3+), password* (6+; optional on edit).
- API (admin cookie required): GET/POST /api/admin/clients, PATCH/DELETE /api/admin/clients/{id}. Duplicate username -> 409.
- Client login: React /cliente/login -> POST /api/client/login (cookie `wr_client_session`, role client); inactive -> 403; GET /api/client/me (401 if deleted/inactive); POST /api/client/logout.
- Portal /wr/portal-admissional.html (client view) requires client session else redirects to /cliente/login?next=...; shows "Olá, {name}" + Sair (client-logout-button). Admin view ?visao=administrador still requires admin session.
- Tickets remain browser-localStorage (not per-client yet).

## Chamados no servidor (v3)
- Tickets in Mongo `tickets` (protocol WR-0001 via `counters`), attachments in Emergent Object Storage (`ticket_files` metadata, path wr-contabilidade/tickets/{ticket_id}/{uuid}.{ext}); PDF/JPG/PNG/DOCX/XLSX, 10 MB each, 15 per request.
- Client: GET/POST /api/client/tickets (multipart: `data` JSON + `files`), POST /api/client/tickets/{id}/supplement (only when request_first and not yet supplemented). Admin: GET /api/admin/tickets, PATCH /api/admin/tickets/{id} (multipart data {status,response} + files). Download: GET /api/tickets/files/{file_id} (admin, or owning client; else 404).
- Portal client view lists "Meus chamados"; protocol search limited to own tickets. Demo/"prévia" texts removed.
- Emails (Emergent managed, from "WR Contabilidade", reply-to OFFICE_EMAIL=wellingtonjrsantos53@gmail.com): new ticket / supplement -> office; admin update (status/response/files changed) -> client email if registered; contact form -> office. Failures are logged, never break requests.
- Contact form: POST /api/contact (public, 3 per IP / 10 min) stored in `contacts`; admin panel tab "Mensagens" (GET /api/admin/contacts, PATCH /api/admin/contacts/{id}/read).
- Publish: admin "Publicar no site" -> PUT /api/admin/site/content (keys services/gallery/themes/reviews/social, <=12MB); site loads GET /api/site/content on page load and overrides embedded defaults.
- WhatsApp floating button (data-testid whatsapp-float) + OG/JSON-LD SEO tags in wr/index.html.

## v4 tweaks
- Public site no longer shows the office e-mail (contact block, FAQ, JSON-LD). Location copy: "Parnaíba-PI, Brejo-MA e região". WhatsApp floating button is smaller and gold (#e2b75f), footer padded so it doesn't cover links. Office e-mail still used server-side for notifications (OFFICE_EMAIL).

## Meus colaboradores (v5)
- Collection `collaborators` (unique client_id+matricula): matricula, nome, cpf, nascimento, cargo, admissao, telefone (ISO dates), exames[{ultimo,vencimento,tipo}], ferias[{aquisitivo_inicio,aquisitivo_fim,avos,data_limite,status,ultimas_ferias}]. Server computes exame_dias, ferias_atual (first V/P period by limit, else first A), ferias_dias using today in America/Fortaleza.
- Admin: panel tab "Colaboradores" (admin-colab-tab): pick client, import files, manual add/edit (basic + first exam + first vacation period), delete. API: GET/POST /api/admin/clients/{client_id}/collaborators, PATCH/DELETE /api/admin/collaborators/{id}, POST /api/admin/clients/{client_id}/collaborators/import (multipart `files`).
- Import (lib/importers.py): "Dados trabalhador" .xlsx (only Matrícula, Nome, CPF, Data de nascimento, Cargo, Data de admissão, Número de telefone); PDFs "Controle de Férias" and "Exames Ocupacionais SST" via pdftotext -layout (pypdf fallback). Merge by matrícula; re-import updates. Warns when report CNPJ differs from the client's CNPJ.
- Client portal: subnav buttons Acompanhamentos / Meus colaboradores (client-tab-colabs): summary counts, search, cards with exam status (Vencido / Vence em ≤60 dias / Em dia) and férias status; CPF masked for client.
