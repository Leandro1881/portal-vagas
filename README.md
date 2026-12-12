# Portal de vagas: pipeline de dados diário (Analytics Engineer / Data Engineer)

Pipeline de dados ponta a ponta que roda todo dia sozinho. Ele coleta vagas de 8 fontes públicas, normaliza tudo num
schema único, deduplica, guarda o histórico com ciclo de status e dá a cada vaga uma nota de aderência de 0 a 100,
determinística e explicável. O resultado é publicado como site estático.

**Site ao vivo:** https://leandro1881.github.io/portal-vagas/ (atualizado diariamente pelo GitHub Actions)

## Arquitetura

```mermaid
flowchart LR
    subgraph Fontes["Ingestão: 8 fontes"]
        A1["APIs REST<br/>Get on Board · Remotive<br/>Himalayas · Jobicy"]
        A2["APIs de ATS<br/>Greenhouse · Lever · Ashby"]
        A3["RSS/XML<br/>We Work Remotely"]
    end
    Fontes --> N["Normalização<br/>schema único · região<br/>salário · senioridade"]
    N --> F["Filtros e trilhas<br/>título · região · idade"]
    F --> S["Score 0–100<br/>regras em YAML"]
    S --> D["Dedupe<br/>URL canônica + empresa/título"]
    D --> DB[("SQLite<br/>upsert incremental<br/>nova · vista · expirada")]
    DB --> R["Site estático<br/>GitHub Pages"]
    DB --> RP["Relatório<br/>por execução"]
```

Orquestração: GitHub Actions com cron diário. Cada execução roda os testes, coleta, grava e publica. O SQLite e o
cache HTTP persistem entre execuções pelo cache do Actions.

## Destaques de engenharia

- **Ingestão heterogênea:** 8 conectores isolados (`vagas/sources/`) para JSON REST, APIs de ATS e RSS. Cada um
  devolve o mesmo contrato de dados.
- **Modelagem e normalização:** schema único com região, modalidade, salário (moeda e período só quando a fonte
  informa), senioridade e stack. Inclui regras de qualidade, como detectar vaga "Worldwide" que na verdade é só EUA.
- **Carga incremental idempotente:** upsert por id estável, `first_seen_at` por vaga e ciclo de status
  `nova → vista → expirada`. A expiração vem de ausência na fonte (só em fontes de listagem completa) ou de URL com
  404/410.
- **Deduplicação entre fontes:** primeiro por URL canônica, depois por empresa + título. Fica a versão de maior nota.
- **Regra de negócio configurável e auditável:** a nota é 100% declarativa em `config.yaml` (pesos, penalidades,
  trilhas). Cada vaga mostra "Por que essa nota", com o detalhe por critério.
- **Qualidade:** 38 testes com pytest sobre fixtures reais anonimizadas. O CI roda os testes antes de cada publicação.
- **Resiliência e coleta responsável:** só APIs e feeds documentados, com ToS e robots.txt verificados por fonte.
  Rate limit de 1 req/s por domínio, cache em disco, backoff exponencial em 429/5xx respeitando `Retry-After`. Se uma
  fonte falha, o erro vai para o relatório e a execução continua.
- **Privacidade:** nenhum dado pessoal no repositório. Credenciais só em variáveis de ambiente ou GitHub Secrets.

## Stack

Python 3.12 (httpx, feedparser, PyYAML) · SQLite · pytest · GitHub Actions (cron, cache, artifacts) · GitHub Pages

## Estrutura

```
vagas/
  sources/     conectores por fonte (ats, getonboard, himalayas, jobicy, remotive, weworkremotely)
  net.py       cliente HTTP: rate limit, cache, backoff
  normalize.py schema único e regras de região, salário e senioridade
  filters.py   filtros e trilhas
  score.py     nota de aderência explicável
  dedupe.py    deduplicação entre fontes
  store.py     SQLite: upsert, histórico e expiração
  render.py    geração do site estático
  run.py       orquestra a execução
tests/         testes e fixtures reais anonimizadas
config.yaml    fontes, trilhas, filtros e pesos da nota
```

---

# Documentação técnica

> Fontes ativas: Get on Board, Remotive, We Work Remotely, Greenhouse, Lever, Ashby, Himalayas e Jobicy.
> Workable está pronta, mas sem empresas.

## Como rodar

```bash
python -m pip install -r requirements.txt
python -m vagas.run --sample 20      # coleta, nota, site e amostra no terminal
python -m pytest                     # testes
```

Abra `site/index.html` no navegador. O relatório de cada execução fica em `data/reports/`.

Opções:
- `--sources remotive,getonboard` roda só essas fontes.
- `--no-url-check` pula a checagem de 404/410.

## Arquivos de configuração

| Arquivo | Conteúdo |
|---|---|
| `config.yaml` | fontes, trilhas, filtros de título, regiões aceitas, pesos e penalidades da nota, notificação |
| `profile.yaml` | **só skills** e lacunas (padrões regex). Sem nenhum dado pessoal. |
| `companies.yaml` | empresas consultadas em Greenhouse, Lever, Workable e Ashby. O coletor lê só a seção `aprovadas`. Antes de incluir um token, valide-o na API. |

**Trilhas** (`config.yaml > trilhas`). Uma vaga pode cair em mais de uma.

| Trilha | Título | Regiões | Outras regras |
|---|---|---|---|
| `ae_gringa` | AE | LATAM, Americas, Worldwide, Anywhere | remoto |
| `ae_nacional` | AE | Brazil | remoto ou híbrido em São Paulo |
| `de_brasil` | DE | Brazil | remoto ou híbrido em São Paulo |
| `de_latam` | DE | LATAM, Americas, Worldwide, Anywhere | remoto, qualquer stack |
| `de_nearshore` | DE | LATAM, Americas, Worldwide, Anywhere | remoto **e** Databricks citado |

Títulos excluídos em todas as trilhas: junior, jr, associate, entry level, intern, estágio, trainee, manager, gerente, head, director, diretor, coordenador.

**"Worldwide" que é só EUA:** às vezes a região declarada é genérica ("Worldwide", "Anywhere") mas o texto do anúncio
mostra que a vaga é só para os EUA. Isso acontece, por exemplo, no WWR. Nesse caso a região vira `USA` e a vaga sai das trilhas.

Para decidir, o coletor procura dois tipos de sinal no texto:

- **Sinal forte, basta um:** "US only", "must reside in the US" ou "authorized to work in the US".
- **Sinal fraco, precisa de dois:** "401(k)", "E-Verify", "US applicants" ou "pay transparency".

A regra fica em `vagas/normalize.py`, função `restrict_generic_regions`.

## Fontes: o que a documentação e os termos dizem

Verificado em **2026-12-08** (Ashby, Himalayas, Jobicy, RemoteOK, SmartRecruiters e Gupy em **2026-12-09**). Regra do projeto: nada de scraping de páginas. Só APIs, feeds ou endpoints públicos
documentados, e só se o ToS e o robots.txt não proibirem.

### Em uso

**Get on Board.** Usa `GET https://www.getonbrd.com/api/v0/search/jobs`.
- O OpenAPI (`/doc/openapi.yaml`) descreve a Public API assim: "Open to anyone… No authentication required."
- Os termos estão na ToS §7.1 (https://www.getonbrd.com/about/tos#public-api-use) e no guia
  https://www.getonbrd.com/help/how-can-i-use-get-on-board-public-api-to-show-jobs-on-my-site. Eles exigem:
  - mostrar "Get on Board" como fonte e linkar o `public_url`;
  - mandar o candidato para o site deles;
  - mostrar título, empresa, salário e local sem alteração;
  - manter a análise própria separada e rotulada;
  - atualizar ao menos a cada 24h;
  - não cobrar de quem busca vaga, não revender os dados e não treinar modelos.
- O robots.txt tem `Allow: /` e `Content-Signal: search=yes, ai-train=no`.
- **Salário:** a API devolve `min_salary` e `max_salary` sem moeda nem período. Por isso esses valores
  ficam só em `salary_raw`, como texto, e não entram nos campos numéricos.
- `remote_modality=fully_remote` vira a região "Anywhere". Pela doc da API, esse modo limpa
  regiões, países e cidades.

**Remotive.** Usa `GET https://remotive.com/api/remote-jobs`.
- A documentação (https://github.com/remotive-com/remote-jobs-api) e o aviso legal que vem no próprio JSON
  autorizam o uso com condições:
  - linkar a URL da Remotive e citar a Remotive como fonte;
  - não repassar as vagas para outros job boards (Jooble, Google Jobs, LinkedIn…);
  - não usar as vagas para captar e-mails;
  - fazer no máximo 4 chamadas por dia. Mais de 2 por minuto é bloqueado.
- As vagas chegam com 24h de atraso.
- **Atenção:** o robots.txt tem `Disallow: /api/*`. Mesmo assim a API foi incluída, por decisão do dono do
  projeto, porque é documentada e liberada explicitamente para esse uso.
- **Limitação observada:** hoje a API pública ignora `category`, `search` e `limit` e devolve só as cerca de 15
  vagas mais recentes de qualquer área. Por isso fazemos 1 chamada por execução, com cache de 6h.
  Como a lista é parcial, sumir dela não quer dizer que a vaga fechou: `expira_por_ausencia: false`.
  Nesse caso a expiração vem só da checagem de URL.

**Greenhouse (Job Board API).** Usa `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`.
- A doc oficial (https://developers.greenhouse.io/job-board.html) diz que só o POST de candidatura exige auth,
  e avisa: "Requests may be rate limited".
- O robots.txt só bloqueia `/embed/`.
- Consulta apenas os tokens aprovados em `companies.yaml`.

**Lever (Postings API).** Usa `GET https://api.lever.co/v0/postings/{site}?mode=json`.
- O README oficial (https://github.com/lever/postings-api) diz: "published postings are publicly viewable.
  These jobs may be scraped by third parties."
- O robots.txt tem `Allow: /` e `Crawl-delay: 1`.
- Quando o anúncio tem `salaryRange`, usamos moeda e período estruturados.

**Workable.** Usa `GET https://apply.workable.com/api/v1/widget/accounts/{conta}?details=true`.
- A help center ("Using the Workable API to create a careers page") cita o endpoint público
  `www.workable.com/api/accounts/{subdomain}`, que redireciona para este.
- A doc não diz explicitamente que o endpoint vale para scripts de terceiros. Foi incluída por decisão do dono do
  projeto.
- O robots.txt tem `Disallow:` vazio.
- A Workable devolve **429** quando há muitas consultas a contas inexistentes. Só use contas confirmadas.

**We Work Remotely (RSS).** Usa `https://weworkremotely.com/remote-jobs.rss` e `/categories/remote-back-end-programming-jobs.rss`.
- Os feeds são públicos, e o robots.txt tem `Allow: /`.
- A página de termos devolve 403 (Cloudflare) para clientes automatizados. Por isso o ToS foi **lido e confirmado
  pelo dono do projeto no navegador em 2026-12-08**.
- O feed traz só as ~100 vagas mais recentes, então `expira_por_ausencia: false`.

**Ashby.** Usa `GET https://api.ashbyhq.com/posting-api/job-board/{empresa}?includeCompensation=true`.
Lido em 2026-12-09.
- A doc (https://developers.ashbyhq.com/docs/public-job-posting-api) descreve um GET sem autenticação. O uso
  previsto é "If you host your own careers page, you can use this data to populate it".
- A doc não cita restrições a terceiros nem rate limit. É a mesma situação do Greenhouse e do Lever.
- `https://api.ashbyhq.com/robots.txt` devolve 401, ou seja, não há robots publicado. Pela RFC 9309, um erro 4xx
  no robots não bloqueia a coleta.
- **Salário:** só é usado quando `shouldDisplayCompensationOnJobPostings` é true, isto é, quando aparece no anúncio.
  A moeda e o período vêm de `summaryComponents` (`currencyCode` e `interval`).
- Empresas aprovadas em `companies.yaml`.

**Himalayas.** Usa `GET https://himalayas.app/jobs/api/search?q=...&country=BR&sort=recent`. Lido em 2026-12-09.
- **Página da API** (https://himalayas.app/api):
  - não precisa de chave; com chave gratuita o limite é 60/min, sem chave é "lower" (sem número publicado);
  - "Show a visible link to the job on Himalayas or to himalayas.app as the source";
  - "Remove jobs once they expire".
- **Termos** (https://himalayas.app/terms):
  - §30A libera o uso da API "in line with their published documentation and rate limits";
  - §113 permite uso pessoal "You do not need to ask us first", exige candidatura pelo `applicationLink` e
    atribuição, e proíbe repassar as vagas a "other job boards, aggregators, job search engines, Google Jobs".
- **Como cumprimos:**
  - o link da vaga é o `applicationLink`, uma página no himalayas.app;
  - o card mostra "Fonte: Himalayas";
  - vagas com `expiryDate` vencido são descartadas;
  - o site não emite JSON-LD `JobPosting` nem feed.
- **robots.txt:** bloqueia `/jobs*&page=`, então lemos só a página 1 de cada busca, com até 20 vagas. Por isso
  `expira_por_ausencia: false`.
- **Salário:** `salaryPeriod` vem "annual" por padrão mesmo sem salário. Só usamos quando há valor e `currency`.

**Jobicy.** Usa `GET https://jobicy.com/api/jobs?count=100&geo=latam,brazil`. Segue o `nextCursor` por até 3
páginas. Lido em 2026-12-09.
- **Documentação** (https://jobicy.com/jobs-rss-feed e https://github.com/Jobicy/remote-jobs-api):
  - API pública, sem chave;
  - limite de 30 req/s por IP;
  - "Start a new automated pass no more than once per hour";
  - "Avoid scheduling cron jobs at minute 00".
- **Termos** (https://jobicy.com/terms):
  - §7.2(e) proíbe scraping "other than via our official API under its terms";
  - o Fair Use pede "Clearly credit Jobicy as the original source" e que os links de candidatura apontem para a
    vaga no Jobicy.
- **Como cumprimos:**
  - a URL da vaga é a `url` do Jobicy e o card mostra "Fonte: Jobicy";
  - o cache nunca fica abaixo de 1 h, nem no `--forcar`;
  - o cron do Actions roda no minuto 17.
- **robots.txt:** não bloqueia `/api/jobs`.
- **Expiração:** a API só devolve vagas dos últimos 7 dias. Por isso `expira_por_ausencia: false`.
- **Rendimento:** no primeiro teste, 248 vagas e 3 de dados, todas restritas a México ou Argentina. A fonte fica
  ligada para pegar vagas LATAM e Brasil quando aparecerem.

### Lidas e não ligadas (2026-12-09)

| Fonte | O que encontramos |
|---|---|
| RemoteOK | A API (`/api`) exige link de volta sem `nofollow` e citar "Remote OK" como fonte. No teste, 0 de 100 vagas eram de dados. |

### Descartadas

| Fonte | Motivo |
|---|---|
| Jobgether | A ToS (https://jobgether.com/terms-of-use) proíbe "extracting its content by automated means" (§4.5) e "extraction, data mining, scraping" (§9). A API `/api/v1/jobs` diz ser "intended for AI agents/assistants". |
| Torre | O robots.txt tem `Disallow: /api/`. A ToS proíbe "spider, crawl, or scrape". Não há API pública de vagas sem key. |
| Wellfound | A ToS (III.4 e III.6) proíbe "scraping" e "any automated system". Não há API pública de vagas. |
| LinkedIn | Proibido pela regra do projeto. |
| SmartRecruiters | O `https://api.smartrecruiters.com/robots.txt` tem `User-agent: *` / `Disallow: /`. Só o LinkedInBot é liberado. |
| Gupy | A API de vagas (`api.gupy.io/api/v1/jobs`) exige token Bearer. Pela doc, só clientes dos planos Premium e Enterprise geram o token ("The Gupy API is available to customers on the Premium and Enterprise plans"). Não há endpoint público documentado. |

## Boas práticas de coleta

- `User-Agent` identificado, sem dados pessoais.
- No máximo **1 requisição por segundo por domínio** (`vagas/net.py`).
- Cache em disco (`.cache/http`, 6h por padrão).
- Backoff exponencial em 429 e 5xx, respeitando `Retry-After`.
- Se uma fonte ou empresa falhar, o erro vai para o relatório e a execução segue.

## Nota de aderência (0–100)

Os pesos estão em `config.yaml > scoring`:

| Critério | Peso | Regra |
|---|---|---|
| Título | 25 | pontos do termo-alvo que casa (ex.: `analytics engineer` 25, `data engineer` 22) |
| Stack | 30 | tecnologias reconhecidas no anúncio que você tem ÷ total reconhecido (sem nenhuma reconhecida: 50%) |
| Senioridade | 15 | pleno ou sênior 100%; especialista 80%; lead/staff 50%; não identificada 50% |
| Região e remoto | 20 | remoto em região aceita 100%; híbrido em SP 60%; remoto sem região informada 50% |
| Salário | 10 | ≥ alvo 100%; abaixo do alvo 0%; informado mas sem alvo na moeda 70%; ausente 50% (neutro) |

**Penalidades** por lacuna exigida no anúncio: dbt −10, Snowflake −8, AWS −8, Kafka −5. Quando a lacuna aparece só como
"desejável" (seção *nice to have*, *plus*, *diferencial*…), a penalidade é multiplicada por 0,3. O teto total é −30.
Cada vaga mostra "Por que essa nota", com a tabela de critérios e as listas **você tem** e **falta**.

## Status das vagas

- **nova:** primeira vez vista.
- **vista:** já apareceu antes.
- **expirada:** sumiu de uma fonte que respondeu sem erro e cuja listagem é completa, ou a URL devolveu 404 ou 410.
  - A checagem de URL cobre até 30 vagas por execução, a cada 3 dias por vaga.
  - Antes de cada checagem, o robots.txt do site da vaga é respeitado.
  - Vaga que continua na fonte mas deixou de passar no filtro (ex.: você mudou o config) sai do site sem ser
    marcada como expirada.

O dedupe compara a URL canônica e depois o par empresa + título. Fica a versão de maior nota; no empate, vence o ATS
da própria empresa.

## Privacidade

- Nenhum dado pessoal no repositório: `profile.yaml` tem só skills.
- O `.gitignore` exclui `data/`, `.cache/`, `.env`, `*.pdf` e `*.docx`.
- O status das vagas (salvar, aplicada, descartada) fica só no `localStorage` do navegador.

## Agendamento diário (09:00 local, 09:17 no Actions)

Há duas opções. Escolha **uma**: rodar as duas duplica as chamadas às APIs.

### a) Local: Windows (Agendador de Tarefas) ou cron

O script [scripts/run_daily.ps1](scripts/run_daily.ps1) roda a coleta e grava o log em `data/reports/agendado.log`.
Para registrar a tarefa, rode no PowerShell:

```powershell
$script = (Resolve-Path .\scripts\run_daily.ps1).Path
schtasks /Create /TN "PortalVagas" /SC DAILY /ST 09:00 /F `
  /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$script`""
```

Sobre a tarefa:
- O horário segue o fuso do Windows. Com o PC em Brasília, 09:00 é 09:00 BRT.
- O PC precisa estar ligado nesse horário.
- Remover: `schtasks /Delete /TN "PortalVagas" /F`.

**Linux/macOS:** abra `crontab -e` e adicione:

```cron
CRON_TZ=America/Sao_Paulo
0 9 * * * /caminho/para/portal-vagas/scripts/run_daily.sh
```

O site fica em `site/index.html`. Abra o arquivo direto no navegador.

### b) GitHub Actions + GitHub Pages

O workflow é [.github/workflows/daily.yml](.github/workflows/daily.yml). Ele roda às 12:17 UTC (09:17 BRT) e também
tem o botão **Run workflow** para rodar na hora. A cada execução ele:
1. roda os testes;
2. coleta e gera o site;
3. publica `site/` no GitHub Pages.

Para ativar:
1. Crie o repositório e faça o push.
2. Em **Settings > Pages > Source**, escolha **GitHub Actions**.
3. Rode o workflow uma vez pelo botão **Run workflow**.

> ⚠️ **O site fica PÚBLICO na internet se o repositório for público.** GitHub Pages a partir de repositório privado
> exige plano pago (Pro, Team ou Enterprise), e mesmo assim a página continua pública, a menos que a organização
> use Enterprise com controle de acesso. A página tem `noindex`, mas qualquer pessoa com o link consegue abrir.
> Ela mostra só vagas e notas, nenhum dado pessoal. Mesmo assim, ela revela que você está procurando emprego.

Outros detalhes:
- **Histórico:** o SQLite e o cache HTTP persistem entre execuções pelo cache do Actions. Se ninguém usar o cache por
  7 dias, ele expira e o histórico recomeça, com todas as vagas aparecendo como novas.
- **Relatório:** cada execução publica o relatório como artifact, guardado por 14 dias.
- **Agenda:** roda às 09:17 BRT (`17 12 * * *`), fora do minuto 00, como o Jobicy pede. O cron do Actions pode atrasar alguns minutos em horários de pico.

## Atualizar na mão (botão ↻ Atualizar)

O portal tem um botão **↻ Atualizar** no topo. O que ele faz depende de onde a página está aberta:

- **Online (GitHub Pages):** abre a página do workflow no GitHub. Lá, clique em **Run workflow** e depois no botão verde
  **Run workflow** (precisa estar logado). Em cerca de 3 minutos o site é republicado; então use **Recarregar página**.
  A página não dispara o workflow sozinha porque isso exigiria um token do GitHub dentro de um site público.
- **Local (arquivo no PC):** mostra o atalho [scripts/atualizar_agora.cmd](scripts/atualizar_agora.cmd). Dois cliques nele
  coletam as vagas na hora (1 a 3 min) e reabrem o site.

A atualização manual (`python -m vagas.run --forcar`, usada pelos dois caminhos) ignora o cache HTTP de 6h. A exceção
é a Remotive (`respeitar_cache_sempre: true`), que pede no máximo 4 chamadas por dia.

A URL do workflow é detectada sozinha no GitHub Actions (`GITHUB_REPOSITORY`). Para a cópia local também mostrar o
link do site online, preencha `site.github_repo` no `config.yaml` (ex.: `usuario/portal-vagas`).

## Notificação (opcional, desligada)

Avisa sobre vagas **novas** com nota ≥ 80 em alguma trilha. Para ligar, mude `notificacao.enabled: true` no
`config.yaml` e escolha `metodo`:

- **ntfy:** defina `NTFY_TOPIC` (e, se quiser, `NTFY_SERVER`; o padrão é https://ntfy.sh). Atenção: no ntfy.sh, um tópico é
  público para quem souber o nome. Use um nome longo e aleatório.
- **smtp:** defina `SMTP_HOST`, `SMTP_PORT` (padrão 587, STARTTLS), `SMTP_USER`, `SMTP_PASSWORD` e `SMTP_TO`. No Gmail,
  use uma *senha de app*, nunca a senha da conta.

Onde guardar as credenciais:
- **Local:** em variáveis de ambiente.
- **No GitHub:** em **Settings > Secrets and variables > Actions**.
- **Nunca** no repositório.

## Testes

```bash
python -m pytest
```

Os testes cobrem normalização, filtros, trilhas, scoring, dedupe, ciclo de status no SQLite, rate limit e backoff HTTP,
render seguro do JSON e notificação. As fixtures em `tests/fixtures/` são respostas **reais** das APIs:
- Get on Board, Remotive e Greenhouse saíram de respostas em cache, anonimizadas (empresa vira "Empresa N",
  e-mails e telefones removidos, descrições truncadas).
- Lever usa o board público de demonstração da própria Lever (`leverdemo`).
- We Work Remotely usa 6 itens do feed RSS real, com a empresa anonimizada.

Para regenerá-las, rode `python tools/make_fixtures.py <lever.json>` e `python tools/make_wwr_fixture.py`.
