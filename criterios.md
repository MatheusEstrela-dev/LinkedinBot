# Critérios do bot — como as vagas são buscadas, pontuadas e enviadas

Este documento explica, em linguagem simples, o que o código faz em cada etapa.
Tudo o que é configurável fica em [`config/profile.json`](config/profile.json).

---

## 1. Fluxo geral

```
cron-job.org (9h, 12h, 15h, 18h, 21h) + reserva do GitHub (9h07…21h07)
        │
        ▼
main.py ──► scraper.py ──► busca vagas no LinkedIn
        │                    ├─ API pública do LinkedIn (guest_scraper.py) — sem login
        │                    ├─ busca dedicada às empresas em destaque (Nubank, Sydle)
        │                    ├─ comunidades: GitHub, ProgramaThor, Gupy, GeekHunter, Vagas de Programador,
        │                    │   agregadores vagasphp/vagaspython (Catho, Remotar, Coodesh, Nerdin…)
        │                    └─ busca internacional (se "international.enabled")
        ▼
   para cada vaga:
        ├─ já foi enviada antes? (data/jobs.db) ──► sim: ignora
        ├─ calcula o score (matcher.py, 0 a 100)
        └─ score ≥ min_score? ──► sim: salva no banco + envia no Telegram (notifier.py)
```

| Arquivo | Papel |
|---|---|
| `main.py` | Orquestra tudo (pipeline). |
| `src/scraper.py` | Monta as buscas e junta os resultados. |
| `src/guest_scraper.py` | Busca pela API pública do LinkedIn (sem login, sem navegador). |
| `src/matcher.py` | **Regras de pontuação (match).** |
| `src/database.py` | Guarda as vagas já enviadas, para não repetir. |
| `src/notifier.py` | Monta e envia a mensagem no Telegram, e envia alertas. |
| `src/auth.py` | Login com e-mail/senha (só usado se `browser_scraper` estiver ligado). |

> O scraper com navegador + cookie `li_at` está **desligado** por padrão: o LinkedIn
> derruba o cookie quando ele é usado pelos servidores do GitHub. Para religar,
> coloque `"browser_scraper": true` no `profile.json` (aí volta o aviso de cookie expirado).

---

## 2. Quais vagas são buscadas

Para cada item de `target_roles` (hoje `"PYTHON"`, `"Laravel"`, `"Desenvolvedor PHP"`
e `"Full Stack Developer"`), o bot pesquisa no LinkedIn com estes filtros.
Termos curtos trazem mais vagas: a antiga busca "Desenvolvedor PHP Laravel"
exigia as três palavras e às vezes voltava vazia.

| Filtro | Valor | De onde vem |
|---|---|---|
| Local | `Brazil` (ou a cidade, se `accept_remote` for `false`) | `location`, `accept_remote` |
| Período | Última semana | fixo no código |
| Senioridade | pleno → "Pleno-sênior" do LinkedIn | `seniority` |
| Modalidade | Remoto + Híbrido (se `accept_remote: true`) | `accept_remote` |
| Quantidade | até 25 vagas por cargo | fixo no código |

Mapeamento de senioridade (filtro do LinkedIn):

| `seniority` | Filtro aplicado |
|---|---|
| `junior` | Estágio + Assistente/Júnior |
| `pleno` | Pleno-sênior |
| `senior` | Pleno-sênior + Diretor |

### Vagas de comunidades (fora do LinkedIn)

Rodam depois das buscas no LinkedIn e antes das internacionais. Cada vaga
mostra a origem na mensagem (**📌 Fonte: …**).

| Fonte | Como é lida | Configuração |
|---|---|---|
| **Repositórios de vagas no GitHub** — `backend-br/vagas` (só as com label `verificada`), `phpdevbr/vagas`, `pydevbr/vagas` | API pública do GitHub: issues abertas criadas nos últimos 7 dias. Os labels (nível, CLT/PJ, Remoto, PHP, Laravel…) e as seções do formulário (faixa salarial, localização) viram os campos da vaga | `github_repos` |
| **ProgramaThor** | Listagem pública do site: cada card já traz empresa, local, salário, nível, regime e tecnologias | `programathor_paths` (hoje `/jobs`, `/jobs/page/2`, `/jobs-php`, `/jobs-laravel`, `/jobs-python`) |
| **GeekHunter** | Listagem `/pt/vagas` (liberada no robots.txt): as vagas vêm embutidas no HTML com título, nível, modalidade, regime/salário, skills e cidade. Lê até 3 páginas, só vagas dos últimos 7 dias | `geekhunter_pages` (hoje 3) |
| **Vagas de Programador** (Vagas PJ) | Arquivo Markdown com todas as vagas abertas, feito para leitura automática (`llms-full.txt`). Todas são **PJ** | `vagasdeprogramador` (`true`/`false`) |
| **Agregadores vagasphp / vagaspython** (wouerner.dev) | API JSON pública de um projeto aberto que já coleta de ~12 fontes (Gupy, Sólides, **Catho**, **Remotar**, **Coodesh**, **Nerdin**, **Recrutei**, **UpVagas**, **InHire**, ProgramaThor, GitHub, LinkedIn) e filtra só vagas de desenvolvimento PHP / Python. Janela de 72 h, campos já normalizados (modalidade, nível, CLT/PJ, stack, salário, link original). Vagas do LinkedIn, Gupy e ProgramaThor usam o mesmo id das buscas próprias do bot, para não chegarem em dobro | `wouerner_sites` (hoje `vagasphp`, `vagaspython`) |
| **LaraJobs** (quadro oficial de vagas de Laravel) | Não tem RSS (as rotas de feed respondem 404). Lê a lista da página inicial (permitida no robots.txt) e mantém só vagas **no Brasil** ou **remotas abertas a Brasil / América Latina / mundo** (ou a 20+ países), dos últimos 7 dias. Vagas fora do Brasil saem como internacionais | `larajobs` (`true`/`false`) |
| **Gupy** | Busca pública do portal (`portal.gupy.io/api/job-search/jobs`), por termo: vagas publicadas nos últimos **30 dias**, com descrição completa, cidade, modalidade (remoto/híbrido/presencial) e regime (CLT/PJ). Ignora "banco de talentos". A empresa vem do endereço da vaga (`onfly.gupy.io` → Onfly) | `gupy_terms` (hoje `laravel`, `php`, `python`, `full stack`, `back-end`) |

> O nível vindo da fonte (ex.: label `Pleno`) completa o título quando o título
> não diz o nível. Fontes com vagas de todas as áreas (GeekHunter, Vagas de
> Programador) também trazem RH, SAP, suporte etc.: sem PHP/Laravel/Python
> elas caem na regra **fora da stack** (máx. 40). O **regime informado pela fonte** (CLT/PJ da Gupy, do
> ProgramaThor ou dos labels do GitHub) vale mais que palavras na descrição.
> A rota da Gupy é interna e sem documentação: a Gupy já trocou de endereço uma
> vez (out/2026). Se trocar de novo, a busca registra o erro no log e o resto segue. Sites analisados que **ficaram de fora**:
>
> | Site | Motivo |
> |---|---|
> | Laravagas | o domínio não existe mais |
> | LaraJobs (RSS) | o feed não existe mais — a lista da página inicial é lida no lugar |
> | Indeed, Glassdoor | sem API pública e com bloqueio anti-bot |
> | Jobbol | site inteiro atrás de verificação de navegador (Cloudflare) — mas as vagas dela chegam pelo LinkedIn |
> | Remote Rocketship | API de vagas reais só para assinantes pagos; o site fica atrás da Cloudflare |
> | empregos.com.br | captcha e robots.txt proibindo robôs |
> | Sydle (página de carreiras) | vagas carregadas por um sistema interno via JavaScript — em vez disso, a Sydle está em `highlight_companies` (busca dedicada no LinkedIn + 🔥 DESTAQUE) |

### Vagas internacionais

Se `international.enabled` for `true`, o bot faz uma busca extra:

- Cargos em inglês: `international.roles` (ex.: `"Python Developer"`, `"Laravel Developer"`).
- Locais: `international.locations` (ex.: `"Worldwide"`, `"Latin America"`).
- **Somente vagas 100% remotas**: a vaga precisa citar remote/remoto/teletrabajo/télétravail
  e não pode citar hybrid/híbrido (a API às vezes ignora o filtro de remoto).
- Até `international.limit` vagas por combinação cargo × local.
- No Telegram aparecem com a etiqueta **🌎 Internacional (remoto)** e o
  **🗣 idioma** da vaga (Inglês, Espanhol, Francês, Alemão, Italiano ou Português).
  O idioma é estimado contando palavras comuns de cada língua no título + descrição;
  sem descrição, aparece "Não identificado".

---

## 3. Regras de match (pontuação de 0 a 100)

O score é a soma de 4 critérios. Código: [`src/matcher.py`](src/matcher.py).

| Critério | Máximo | Resumo |
|---|---:|---|
| Skills | **40** | stack principal (PHP/Laravel/Python) + demais skills |
| Senioridade | **30** | nível detectado no título bate com o seu |
| Localização | **20** | remoto ou na sua cidade |
| Salário | **10** | faixa da vaga cruza com a sua |
| **Total** | **100** | |

### 3.1 Skills — até 40 pontos

Procura cada skill de `skills` no **título + descrição** (palavra inteira, sem
diferenciar maiúsculas). As skills de `core_skills` (hoje **PHP, Laravel, Python**)
são a sua stack principal e valem mais:

| Parte | Pontos |
|---|---:|
| Stack principal: 1 core skill citada | **18** |
| Stack principal: 2 ou mais (ex.: PHP + Laravel) | **25** |
| Demais skills: 3 pts cada | até **15** |
| Vaga sem descrição (LinkedIn limitou) — demais skills | mínimo **7** (neutro) |

**Termos do ecossistema contam como a skill** (`_ALIASES` em `src/matcher.py`):

| Skill | Também conta |
|---|---|
| PHP | Laravel, Symfony, CodeIgniter, Composer, PHPUnit |
| Laravel | Lumen, Livewire, Filament, Eloquent, Inertia |
| JavaScript | JS, TypeScript, Vue, Vue.js, React, Node.js |
| SQL | MySQL, MariaDB |
| PostgreSQL | Postgres |
| REST API | RESTful, API REST |
| CSS | Tailwind, Bootstrap, Sass |
| Linux | Ubuntu |

Ex.: "Laravel, Livewire, PostgreSQL, Docker, Git" → PHP + Laravel (25) + 3 demais (9) = **34**.

> 📍 **Fora da região:** vaga que diz ser **presencial ou híbrida** em outra cidade
> (não BH) fica limitada a **40**. Só vale quando a vaga diz isso explicitamente,
> porque no LinkedIn vaga remota às vezes vem com a cidade da empresa no local.

> 🚫 **Fora da stack:** se a vaga tem descrição e **não cita nenhuma core skill**
> (ex.: .NET, Java), o score total fica limitado a **40** — abaixo do corte —
> mesmo que nível e local sejam ótimos.

### 3.2 Senioridade — até 30 pontos

Olha **só o título** da vaga e procura estas **palavras inteiras** (nesta ordem; vale a primeira que achar):

| Nível detectado | Palavras procuradas |
|---|---|
| junior | junior, júnior, jr, entry, estágio, estagiário, trainee, intern, internship |
| pleno | pleno, mid, middle, mid-level, ii, 2 |
| senior | senior, sênior, sr, lead, staff, principal, architect, especialista, iii |

Pontuação (seu `seniority` = `pleno`):

| Situação | Pontos |
|---|---:|
| Nível igual ao seu | **30** |
| Nível vizinho (para pleno: júnior ou sênior) | **15** |
| Título não indica nível | **15** (neutro) |
| Nível distante (ex.: júnior quando você é sênior) | **0** |


### 3.3 Localização — até 20 pontos

| Situação | Pontos |
|---|---:|
| Vaga marcada como remota | **20** |
| Local da vaga contém sua cidade (`location`, ex.: "Belo Horizonte") | **20** |
| Local contém "remote"/"remoto" e `accept_remote` é `true` | **20** |
| Nenhum dos casos | **0** |

Uma vaga é marcada como **remota** se o **título**, o local ou a descrição contiver
`remote`, `remoto`, `trabalho remoto`, `home office` ou `anywhere`. Vagas internacionais são sempre remotas.

### 3.4 Salário — até 10 pontos

O salário vem do campo de salário do LinkedIn (quando existe) ou da descrição
(`src/compensation.py`). Formatos reconhecidos:

- Moedas: **R$ / BRL / reais**, **US$ / USD / $**, **€ / EUR**, **£ / GBP**
- Faixa ou valor único: `R$ 5.000 a R$ 7.500`, `$60,000 - $80,000`, `USD 4k-5k`, `R$ 8 mil`
- Período: **/hora**, **/mês**, **/ano** (ex.: "per year", "mensais", "/hr")

Valores em outra moeda são **convertidos para real** pela cotação do dia
(frankfurter.dev, com open.er-api.com de reserva). Para o score, a faixa vira
**reais por mês** (ano ÷ 12, hora × 160 horas).

| Situação | Pontos |
|---|---:|
| Faixa mensal em reais alcança o seu mínimo (`min_salary` = 5.000) — dentro da faixa ou acima | **10** |
| Vaga não informa salário (a maioria) ou cotação indisponível | **5** (neutro) |
| Paga menos que o seu mínimo | **0** |


---

## 4. Quem recebe notificação

- Só vagas com **score ≥ `min_score`** (hoje **45**) vão para o Telegram.
- **Exceção — empresas em destaque** (`highlight_companies`, hoje **Nubank** e **Sydle**):
  qualquer vaga delas é enviada, **mesmo abaixo do score**, com a etiqueta
  **🔥 DESTAQUE** no topo da mensagem. A comparação é pelo nome da empresa
  (contém o texto, sem diferenciar maiúsculas).
- Além disso, cada execução faz uma **busca dedicada** por empresa em destaque
  (no Brasil, última semana, **qualquer cargo, nível ou modalidade**), para não
  depender de a vaga aparecer nas buscas por cargo. Ela roda logo depois das
  buscas no Brasil e antes das internacionais.
- Cada vaga enviada é salva em `data/jobs.db` e **nunca é reenviada**.
  Conta como a mesma vaga: mesmo ID **ou** mesmo título + empresa (empresas que
  repostam a vaga em vários países com IDs diferentes). Na mesma execução, título
  igual com um nome de empresa contendo o outro ("Onfly" × "Novas oportunidades na
  Onfly!") também conta como repetida — é a mesma vaga vinda de duas fontes.
  O banco é mantido entre execuções pelo cache do GitHub Actions.
- Vagas abaixo do corte **não** são salvas (são reavaliadas na próxima busca,
  mas o score tende a ser o mesmo).

### Exemplo de cálculo

> **"Desenvolvedor Fullstack Pleno"** — remota, sem salário, descrição cita
> PHP, Laravel, JavaScript, HTML, CSS, SQL, Git, Docker

| Critério | Conta | Pontos |
|---|---|---:|
| Skills | PHP + Laravel = 25; + 6 demais × 3 = 18 → limitado a 15 | 40 |
| Senioridade | "pleno" no título = igual ao seu | 30 |
| Localização | remota | 20 |
| Salário | não informado | 5 |
| **Total** | | **95 → enviada** ✅ |

### Faixas práticas

| Score | Interpretação |
|---|---|
| 70+ | Match forte (nível certo, remota/BH e várias skills em comum) |
| 45–69 | Match razoável — **enviada** |
| < 45 | Descartada (fora da stack, nível errado ou local fora) |

> Uma vaga **sênior** de PHP, remota, sem salário, ganha 15 + 20 + 5 = 40 de base
> + 18 por citar PHP = 58 → enviada. Se as sêniores estiverem vindo demais,
> suba o `min_score` (ex.: 55).

---

## 5. Formato da mensagem

```
🔥 DESTAQUE — Nubank              (só para empresas em highlight_companies)
⭐⭐⭐ Score: 62/100
💼 Desenvolvedor Pleno — ACME
🌐 Remoto                         (ou 📍 cidade / 🌎 Internacional + 🗣 idioma)
📝 Contrato: PJ                   (CLT, PJ, CLT ou PJ, Freelance, Estágio… ou "Não informado")
💰 US$ 4.000 – 5.000/mês (≈ R$ 21.600 – 27.000/mês)   (só aparece se a vaga informar)
🔗 Ver vaga
📌 Fonte: backend-br/vagas        (só para vagas de fora do LinkedIn)
✅ Skills… / ❌ Faltando…
```

O **contrato** é detectado por palavras na vaga (CLT, carteira assinada, PJ,
pessoa jurídica, contractor, B2B, freelance, estágio, cooperado) ou pelo
"tipo de emprego" do LinkedIn (*Contract* → PJ).

## 6. Resumo e alertas no Telegram

No fim de **toda** execução chega um resumo — "✅ N vagas novas enviadas" ou
"🔎 nenhuma nova acima do score mínimo" — para você saber que o bot rodou.

Além das vagas, o bot manda **⚠️ aviso** quando:

- A busca terminou com **0 vagas** → veja o log em *Actions* no GitHub.

---

## 7. Como ajustar (cola rápida)

Tudo em `config/profile.json`:

| Quero… | Mude |
|---|---|
| Receber mais vagas | diminua `min_score` (ex.: 40) |
| Receber só as melhores | aumente `min_score` (ex.: 65) |
| Buscar outros cargos | edite `target_roles` |
| Mudar a stack principal | `core_skills` (hoje PHP, Laravel, Python) |
| Mudar faixa salarial | `min_salary` / `max_salary` |
| Limitar o tempo da busca (padrão 15 min) | `search_budget_minutes` |
| Destacar outras empresas | `highlight_companies` (ex.: `["Nubank", "iFood"]`) |
| Mudar os repositórios de vagas do GitHub | `github_repos` (ex.: `{"repo": "nodejsdevbr/vagas"}`) |
| Mudar as listagens do ProgramaThor | `programathor_paths` |
| Mudar os termos buscados na Gupy | `gupy_terms` |
| Desligar vagas internacionais | `"international": { "enabled": false }` |
| Mudar países/regiões internacionais | `international.locations` (ex.: `"United States"`, `"European Union"`) |

Horários de execução: `.github/workflows/bot.yml`, linha `cron`
(o horário é em **UTC** — Brasília = UTC − 3; roda no minuto 7 para evitar a sobrecarga do GitHub no início da hora).
