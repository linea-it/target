# Endpoints públicos que precisam de rate limit

**Aplicações:** Target Viewer, CAnVAS e MyDB

As três aplicações usam o mesmo backend (Django) e expõem as mesmas rotas. Só muda o domínio de cada uma. Nas URLs abaixo, `<host>` é o domínio da aplicação.

A API fica em `https://<host>/api/`. A maioria dos endpoints exige autenticação (sessão via SAML ou cabeçalho `Authorization: Token ...`). Os endpoints listados aqui respondem **sem autenticação**.

Hoje não existe nenhum rate limit configurado, nem no nginx nem na aplicação.

## Endpoints públicos

| URL | Método | O que é | Risco | Limite sugerido |
|---|---|---|---|---|
| `/api/auth-token/` | POST | Troca usuário e senha por um token de API | **Alto**: força bruta de senha | ~5 req/min por IP |
| `/admin/login/` | GET, POST | Login do Django Admin | **Alto**: força bruta de senha | ~5 req/min por IP |
| `/saml2/` (e subrotas) | GET, POST | Fluxo de login SAML | Médio | ~10 req/min por IP |
| `/api/nginx_serve_protected_hips/` | GET | Autorização dos HiPS LSST. É usado internamente pelo `auth_request` do nginx, mas também pode ser acessado diretamente | Médio | ~5 req/s por IP, **apenas no acesso externo** (ver observação) |
| `/api/environment_settings/` | GET | Configurações públicas do frontend (não acessa o banco) | Baixo | ~10 req/s por IP |

## URLs que não devem ter rate limit

| URL | O que é | Por que fica de fora |
|---|---|---|
| `/data/` (e subrotas) | Arquivos estáticos e tiles HiPS (imagens e catálogos) | Ao navegar ou dar zoom no Aladin, o navegador busca dezenas a centenas de tiles por segundo. Um limite quebra o visualizador. |
| `/auth_hips` | Subrequisição interna do nginx (`auth_request`) que chama `/api/nginx_serve_protected_hips/` | É disparada a cada tile das imagens LSST (`/data/releases/lsst/...`). Se for limitada, as imagens deixam de carregar. |
| `/django_static/` | Arquivos estáticos do backend (CSS e JS do Admin) | Arquivos estáticos |
| `/media/` | Arquivos de mídia do backend | Arquivos estáticos |
| `/_next/static/` | Arquivos estáticos do frontend (JS, CSS e fontes) | Carregados em lote a cada abertura de página |

**Health check:** não existe um endpoint dedicado. O mais próximo é `GET /api/environment_settings/`, que é público e não acessa o banco. Se for usado como health check, deixe o IP do monitoramento fora do limite.
