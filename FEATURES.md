# MrScholar: Scholarship and Research Opportunity Hunter

A personal system that finds scholarships, funded programs, research positions and
professors at top- and mid-ranked universities, and keeps them current every day. It
guides you through the **whole application process**: choosing programs, eligibility,
tests, documents (SOP, CV, research proposal, LORs), fees and fee waivers, webinars,
portal submission, interviews, offer, funding and visa. It also builds a **professor
directory**: who works on your topic, what they research, whether they are taking new
students or research fellows, and helps you write a personal email to each one and
track replies. It also covers other ways in, such as research internships, RA posts
and visiting-student programs. It is built with Python and SQLite and runs on free hosting.

Priority: **P0** = first usable version (MVP), **P1** = next, **P2** = later / nice to have.

---

## 0. Onboarding: what are you looking for? (first screen)

Before showing any data, the system asks what kind of opportunity you want. The
answers decide which sources it watches, what it shows first, and how it scores matches.

| # | Feature | Pri |
|---|---------|-----|
| 0.1 | **Opportunity type** (choose one or more): Masters, PhD, research assistant (RA), postdoc, summer research / internship, exchange semester, short course, undergraduate. | P0 |
| 0.2 | **Field of interest** (choose one or more, with sub-fields): Computer Science (AI/ML, data science, cybersecurity, software, HCI...), Robotics, Electrical / Electronics, Mechanical, Civil, Medical / Health (medicine, public health, pharmacy, nursing, biomedical), Life sciences, Physics, Chemistry, Mathematics / Statistics, Business / Economics, Social sciences, Arts / Humanities, Environment / Agriculture, Other (type your own). | P0 |
| 0.3 | **Specific research topics** (free text, e.g. "medical image segmentation", "swarm robotics"): used for research-topic and supervisor matching. | P0 |
| 0.4 | **Funding need**: fully funded only / partial OK / self-funded OK; free-to-apply only or paid applications OK. | P0 |
| 0.5 | **Where**: preferred countries or regions, or "anywhere"; university tier (top / mid / both). | P0 |
| 0.6 | **About you** (short): nationality, current degree, CGPA, English test, start year. Can be skipped and filled in later. | P0 |
| 0.7 | **Interest profiles**: save several, e.g. "CS Masters in Europe" and "Robotics PhD in Japan", and switch between them. Each profile has its own feed, alerts and dashboard. | P1 |
| 0.8 | **Edit anytime** from Settings; the feed and the daily digest update straight away. | P0 |
| 0.9 | **Collector follows interests**: only sources and research topics relevant to the chosen fields are fetched every day; others are checked less often. This keeps the daily job fast and inside free-tier limits. | P1 |

---

## 1. Data collection (the "hunter")

| # | Feature | Pri |
|---|---------|-----|
| 1.1 | **Source registry**: one table of every source we watch (URL, type, country, how to parse it, how often to check, last success, failure count). New sources can be added from the UI without changing code. | P0 |
| 1.2 | **Official scholarship programs**: government and foundation schemes (e.g. Fulbright, Chevening, DAAD, Erasmus Mundus catalogue, MEXT, GKS/KGSP, Australia Awards, Commonwealth, Stipendium Hungaricum, CSC, Türkiye Bursları, Swedish Institute, Holland Scholarship, Eiffel, VLIR-UOS). | P0 |
| 1.3 | **University pages**: graduate admissions, funding and international-scholarship pages of each target university. | P0 |
| 1.4 | **RSS / API sources first, HTML scraping second**: use feeds and open APIs wherever they exist (EURAXESS, university news feeds, OpenAlex). Scrape HTML only where no feed exists. | P0 |
| 1.5 | **Research positions**: funded PhD and RA posts, lab openings, postdocs (EURAXESS, university job boards, lab "join us" pages). | P1 |
| 1.6 | **Polite crawling**: obey robots.txt and each site's terms, rate limit per domain, cache pages, identify with a generic user agent. Sites whose terms forbid scraping are linked to, not copied. | P0 |
| 1.7 | **JavaScript-heavy pages**: optional Playwright fallback for pages that only render in a browser. | P2 |
| 1.8 | **Manual add**: paste a URL or text and the system extracts and saves the opportunity. Useful for things you see on Facebook, Telegram or email. | P0 |

### 1b. Built-in university list (ready on first start)

| # | Feature | Pri |
|---|---------|-----|
| 1.9 | **Default university list shipped with the app**: top- and mid-ranked universities in USA, Canada, UK, Ireland, Australia, New Zealand, Europe (Germany, Netherlands, France, Sweden, Denmark, Finland, Norway, Switzerland, Austria, Belgium, Italy, Spain, Hungary and more), South Korea, Japan, Singapore, Hong Kong, Taiwan, China and Malaysia. Target size: about 1,000-1,500 universities. | P0 |
| 1.10 | **Open data only**: names, websites and countries from ROR (free, open licence); research strength from OpenAlex / the open Leiden Ranking. Commercial rankings (QS, THE) are shown only as links, because their tables cannot be copied freely. Licences re-checked in Phase 0. | P0 |
| 1.11 | **Tier**: top / mid computed from open research data, per university and per field (a university can be top in CS and mid in medicine). You can override any tier. | P0 |
| 1.12 | **Default sources per university**: graduate admissions, international scholarships, funding/fees and job pages; found automatically from each university's website (sitemap and page search) and checked before being enabled. | P0 |
| 1.13 | **Default national scholarship sources** for each country in the list (1.2). | P0 |
| 1.14 | **Turn countries and universities on or off**: only what you enable is checked, which keeps updates fast. Follows your onboarding answers by default. | P0 |

### 1c. Your own sources

| # | Feature | Pri |
|---|---------|-----|
| 1.15 | **Add a source**: a web page, RSS feed, university, lab page, professor page or job board. | P0 |
| 1.16 | **Test before saving**: the app fetches the page and shows what it could extract; you confirm, edit the fields, and choose how often to check it. | P0 |
| 1.17 | **Add a university** that is not in the list: the app looks it up in ROR and finds its admission and scholarship pages. | P1 |
| 1.18 | **Import and export source lists** (JSON/CSV) to share with friends or move to a new computer. | P1 |
| 1.19 | **Report a broken default source** so it can be fixed in the next data pack. | P2 |

## 2. Turning messy pages into clean data

| # | Feature | Pri |
|---|---------|-----|
| 2.1 | **Structured extraction** of each opportunity: title, university, country, degree level, fields, funding type (full / partial / tuition only / stipend), amount, deadline(s), intake, eligibility (nationality, GPA, age, work experience), English test needs (IELTS/TOEFL/Duolingo/waiver), required documents, application fee, fee waiver, official link. | P0 |
| 2.2 | **Rule-based parsers** for known sources, **LLM extraction** (optional, pluggable: a cheap API model or a free local model) for everything else. Every extracted field keeps the sentence it came from, so you can check it. | P0 |
| 2.3 | **Date normalisation**: "15 January", "rolling", "mid-March", time zones, multiple rounds. | P0 |
| 2.4 | **De-duplication**: the same scholarship found on several sites becomes one record with several sources. | P1 |
| 2.5 | **University data from open registries**: ROR (names, country, website), OpenAlex (research output). Tier "top / mid" from a ranking list you choose and can edit. | P0 |
| 2.6 | **Confidence and verification status** per record: `auto-extracted`, `verified by you`, `source changed`, `stale`. | P0 |

## 3. Keeping it fresh (daily updates)

| # | Feature | Pri |
|---|---------|-----|
| 3.1 | **Scheduled runs**: the app checks due sources in the background; a free GitHub Actions job also builds a daily public data pack (see 10.4). | P0 |
| 3.2 | **Change detection**: hash each page; re-extract only when content changed. Shows a diff ("deadline moved from 1 Feb to 15 Feb"). | P0 |
| 3.3 | **Expiry handling**: past deadlines are archived automatically; recurring yearly scholarships get "expected to reopen around <month>" from last year's dates. | P1 |
| 3.4 | **Broken-source alerts**: a source that fails 3 runs in a row is flagged so you can fix its parser. | P1 |
| 3.5 | **Run log page**: what ran, what was new, what changed, what failed. | P1 |
| 3.6 | **Database backups**: a dated snapshot of the SQLite file each week. | P1 |

## 4. Finding and analysing opportunities

| # | Feature | Pri |
|---|---------|-----|
| 4.1 | **Search and filters**: country, degree, field, funding type, deadline range, fee (free / paid / waiver available), English test, university tier. | P0 |
| 4.2 | **"Free to apply" view**: no application fee, or fee waiver available, with how to get the waiver. | P0 |
| 4.3 | **"Closing soon" and "New this week"** lists. | P0 |
| 4.4 | **Fit score**: compares each opportunity with your profile (degree, CGPA, test scores, nationality, field, experience) and explains why it matches or does not. | P1 |
| 4.5 | **Analytics dashboard**: count by country, funding type, deadline month, fee vs. free, tier; deadline calendar heat map; trends over time. | P1 |
| 4.6 | **Saved searches** that notify you when a new match appears. | P1 |
| 4.7 | **Export** to CSV / Excel, and deadline export to calendar (.ics for Google Calendar). | P0 |

## 5. Full application process guide

The guide covers every stage, not only the SOP. Each stage has a checklist, tips, common
mistakes and templates, and the system fills in dates for each of your applications.

| Stage | What the guide covers |
|---|---|
| A. Plan (12-18 months before) | choose degree/field, shortlist countries and universities, budget, timeline |
| B. Eligibility | degree equivalence, CGPA conversion, nationality rules, age and work-experience limits |
| C. Tests | IELTS / TOEFL / Duolingo / PTE, GRE / GMAT, test waivers (English-medium certificate), score sending |
| D. Professor contact | find supervisors, read their work, cold email, follow-ups, online meeting (see section 7) |
| E. Documents | SOP, personal statement, research proposal, academic CV, LORs, transcripts and attestation, writing sample, portfolio, passport, financial proof |
| F. Fees | application fee, fee waiver request, payment methods from your country |
| G. Submission | portal account, form fields, uploads, referee invites, double-check list |
| H. Scholarship forms | separate scholarship applications, embassy / government nominations |
| I. Interview | formats, common questions, research presentation, mock interview checklist |
| J. Decision | offer letters, comparing offers, deposits, deferral, rejections and re-applying |
| K. After the offer | funding confirmation, visa, housing, health insurance, pre-departure |

| # | Feature | Pri |
|---|---------|-----|
| 5.0 | **Stage-by-stage guide** (A to K above) with checklists, tips, mistakes to avoid and links to official pages. | P0 |
| 5.1 | **Step-by-step plan per opportunity**: e.g. 1) check eligibility, 2) take IELTS, 3) contact supervisor, 4) request LORs, 5) write SOP, 6) submit portal form, 7) submit scholarship form, 8) interview. Each step has a date counted back from the deadline. | P0 |
| 5.2 | **Document checklist** per application: transcripts, certificates, passport, CV, SOP, LORs, research proposal, test scores, financial documents; with status. | P0 |
| 5.3 | **Application fee and waiver guide**: fee, currency, payment method, waiver rules, waiver request email template. | P0 |
| 5.4 | **Webinars and info sessions**: date, time (shown in your time zone), registration link or event code, recording link, reminder. | P1 |
| 5.5 | **Scholarship-specific tips**: interview format, selection stages, common mistakes, typical timeline, past results (your notes plus public info). | P2 |
| 5.6 | **Country guides**: application system (e.g. uni-assist in Germany, UCAS for UK undergrad, direct applications), visa basics, cost of living, part-time work rules, links to official pages. | P1 |
| 5.7 | **Interview prep**: question bank by program type, research-presentation outline, your practice notes. | P1 |
| 5.8 | **Offer comparison**: stipend vs. cost of living, tuition covered, duration, supervisor fit. | P2 |

## 6. Statement of Purpose (SOP) and documents

| # | Feature | Pri |
|---|---------|-----|
| 6.1 | **SOP guide**: structure, what committees look for, do and don't list, word-limit handling. | P0 |
| 6.2 | **Program-specific SOP prompts**: pulls the program's own requirements, faculty names and research areas into a writing outline for that application. | P1 |
| 6.3 | **SOP review (optional AI)**: checks a draft you wrote against the program's prompt and word limit, flags vague or generic parts. It gives feedback; it does not write the SOP for you (many programs reject AI-written or copied SOPs). | P1 |
| 6.4 | **Templates**: CV, research proposal outline, LOR request email, professor cold email, fee waiver request. | P1 |
| 6.5 | **Document vault**: versions of your SOPs and CVs, linked to the applications that used them. | P2 |

## 7. Research opportunities and professor directory

### 7a. Finding professors

| # | Feature | Pri |
|---|---------|-----|
| 7.1 | **Research topics by university**: from OpenAlex (free API), top research topics, active departments and growth over recent years. | P1 |
| 7.2 | **Professor directory**: for each target university and your field: name, position (professor / associate / assistant), department, lab name and website, institutional email (only if listed publicly), Google Scholar / ORCID / OpenAlex links. | P0 |
| 7.3 | **What they research**: main topics, 5 most recent papers with one-line summaries, active grants or projects, frequent co-authors, citation counts. Sources: OpenAlex, ORCID, Semantic Scholar, the lab page. | P0 |
| 7.4 | **Topic match**: enter your interests or paste your thesis abstract; professors are ranked by how close their recent papers are to your topic, with the reason. | P1 |
| 7.5 | **Daily refresh**: new papers, new grants and lab page changes of saved professors. | P1 |

### 7b. Is the professor taking students?

No database says this directly, so the system collects **signals** and shows each one with its source and date:

| # | Feature | Pri |
|---|---------|-----|
| 7.6 | **Lab page text**: phrases like "I am looking for PhD students", "open positions", "not accepting students this year". | P0 |
| 7.7 | **Open positions** for that lab on university job boards, EURAXESS, FindAPhD-style listings (where terms allow). | P1 |
| 7.8 | **Funding signals**: newly started grants or projects, which often mean new hiring. Ageing signals: retirement / emeritus status, moved to another university. | P1 |
| 7.9 | **Status label**: `accepting` / `likely` / `unknown` / `not accepting`, with the evidence list, plus your own note after you get a reply. | P0 |

### 7c. Emailing professors

| # | Feature | Pri |
|---|---------|-----|
| 7.10 | **Email templates**: first contact (PhD / Masters research / RA / internship), follow-up after 10-14 days, thank-you after a meeting, request for a reference. | P0 |
| 7.11 | **Personalised draft per professor**: the template is filled with the professor's name, one or two of their recent papers, and how your experience connects. Optional AI helps write the personal paragraph; you always edit it. | P0 |
| 7.12 | **Email quality check**: subject line, length, a specific paper mentioned, CV attached, no copy-paste signs (e.g. wrong name or a paper from someone else). | P1 |
| 7.13 | **Sending**: you send from your own email (copy, or open in your mail app). Optional Gmail send with a small daily limit. No bulk sending: professors ignore mass emails, and they can get your address marked as spam. | P1 |
| 7.14 | **Outreach tracker**: who you emailed, date, reply (positive / negative / no reply), next follow-up date, meeting notes. Follow-up reminders in the daily digest. | P0 |
| 7.15 | **Outreach stats**: reply rate by field, country and template, so you can see what works. | P2 |
| 7.16 | **Privacy**: only public, work-related professor information is stored, used only for your own applications, and deleted on request. | P0 |

### 7d. Other ways in

Besides direct admission, the system tracks and guides these routes, which often lead to funded places:

| # | Feature | Pri |
|---|---------|-----|
| 7.17 | **Research internships for students**: e.g. DAAD RISE, Mitacs Globalink, summer research programs at universities and labs (CERN, OIST, EMBL, KAUST, etc.). | P1 |
| 7.18 | **Research assistant (RA) and project positions**: paid posts on funded projects; often lead to a PhD place. | P1 |
| 7.19 | **Visiting / exchange student programs** and short research stays. | P2 |
| 7.20 | **Profile builders**: publishing (where your field's papers go, preprints on arXiv), conferences and student travel grants, summer schools, open-source and Kaggle (for CS), research reading groups. | P2 |
| 7.21 | **Networking guide**: LinkedIn, alumni from your university at the target, university webinars and virtual fairs, asking current students in the lab. | P2 |
| 7.22 | **Re-application plan**: what to improve after a rejection and when the next round opens. | P2 |

## 8. Tracking your applications

| # | Feature | Pri |
|---|---------|-----|
| 8.1 | **Application tracker** (board view): Interested, Preparing, Submitted, Interview, Accepted, Rejected. | P0 |
| 8.2 | **Your profile**: degree, CGPA, test scores, nationality, fields, experience; used by the fit score and the guides. | P0 |
| 8.3 | **Personal notes and bookmarks** on any opportunity. | P0 |
| 8.4 | **Cost tracker**: fees paid, tests, courier, total spent. | P2 |

## 9. Notifications

| # | Feature | Pri |
|---|---------|-----|
| 9.1 | **Daily digest**: new matches, changed deadlines, deadlines in 7 / 3 / 1 days, upcoming webinars. | P1 |
| 9.2 | **Channels**: Telegram bot (free, easy) and/or email. | P1 |

## 10. Desktop software (Windows, macOS, Linux)

MrScholar is installed and runs on your own computer. Your profile, applications,
documents and professor emails stay on your machine.

| # | Feature | Pri |
|---|---------|-----|
| 10.1 | **Installers** for Windows (.msi/.exe), macOS (.dmg) and Linux (.AppImage/.deb), built automatically by GitHub Actions for each release. | P0 |
| 10.2 | **Local-first**: all data in one SQLite file in the user's app-data folder; works offline with the last downloaded data. | P0 |
| 10.3 | **Background updates**: while the app (or its tray icon) is running, it checks sources on schedule; optional start at login. | P0 |
| 10.4 | **Shared daily data pack**: a free GitHub Actions job collects public opportunity and professor data every day and publishes it as a downloadable file. The app downloads it on start, so data is fresh even if your computer was off. Your personal data is never uploaded. | P1 |
| 10.5 | **System tray and native notifications**: deadline reminders, new matches, professor replies due for follow-up. | P1 |
| 10.6 | **Auto-update** of the app itself (signed update files). | P1 |
| 10.7 | **Secrets in the OS keychain** (AI API key, Gmail token, Telegram token), never in plain files or the repository. | P0 |
| 10.8 | **App lock**: optional password / PIN on open. | P1 |
| 10.9 | **Backup and restore**: export the whole database (and documents) to a file; restore on another computer. | P0 |
| 10.10 | **AI choice in Settings**: off, local model (Ollama, free, private) or cloud API with your own key. | P0 |
| 10.11 | **Open files and links natively**: open official pages in your browser, open drafts in your mail app, attach your CV. | P0 |
| 10.12 | **Optional web version later**: the same backend and UI can also be hosted as a website. | P2 |

## 12. Two guide tabs: "Guide" and "AI Advisor"

AI is **optional**. Everything in sections 0-11 works with AI turned off. The app has two tabs:

**Tab 1: Guide (no AI).** Rule-based and systematic: the stage-by-stage process (section 5),
checklists, dates counted back from deadlines, templates, filters and statistics from the
collected data. Always available, works offline, same answer every time.

**Tab 2: AI Advisor (optional).** Turned on in Settings after data has been collected.
Uses a local model (Ollama, free) or your own cloud API key.

| # | Feature | Pri |
|---|---------|-----|
| 12.1 | **Demand and trend analysis**: from the collected data over time: which fields and countries have the most funded places, which scholarships are growing or shrinking, typical deadlines and requirements, which professors in your field are hiring. Numbers come from the database; the AI explains them. | P1 |
| 12.2 | **Personal strategy**: "what should I do next": based on your profile, interests and the current data: which opportunities to prioritise, what to improve (test score, publications, experience), a month-by-month plan. | P1 |
| 12.3 | **Ask questions about the data** in plain language ("fully funded robotics PhDs in Europe with no application fee"), answered from the database with links to the records. | P1 |
| 12.4 | **Writing help**: personalised professor email paragraph (7.11), SOP feedback (6.3), CV feedback. You always edit; nothing is sent automatically. | P1 |
| 12.5 | **Better extraction**: AI reads messy pages the rule-based parsers cannot (2.2). | P1 |
| 12.6 | **Shows its sources**: every AI answer lists the records and pages it used and the date of the data, so you can check it. | P1 |
| 12.7 | **Provider choice**: off / Ollama (local) / cloud API key; cost estimate shown before large cloud jobs. | P1 |

## 13. Research paper assistant

Helps you find papers like the ones you are looking for, understand them, and write
your own paper. Search and analysis work without AI; the AI parts are optional
(local model or your own API key). You stay the author: the tools help you plan,
understand, cite and check, and every reference is checked to be real.

### 13a. Find similar papers (no AI needed)

| # | Feature | Pri |
|---|---------|-----|
| 13.1 | **Search** by keywords, topic, author or DOI across free sources: OpenAlex, Semantic Scholar, arXiv, Crossref, CORE (open-access full text). Filters: year, field, venue, open access, citation count. | P1 |
| 13.2 | **"More like this"**: start from one or more seed papers (DOI, title or PDF) and get similar papers through references, citing papers, shared authors and topic similarity, ranked with the reason. | P1 |
| 13.3 | **Research alerts**: new papers matching a saved search or citing your seed papers, in the daily digest. | P2 |
| 13.4 | **Link to the rest of the app**: each paper's authors link to the professor directory (section 7), so finding a paper can lead to a supervisor. | P1 |

### 13b. Library

| # | Feature | Pri |
|---|---------|-----|
| 13.5 | **Save papers** into collections with tags and notes; import PDFs; download open-access PDFs legally (publisher OA, arXiv, repositories only). | P1 |
| 13.6 | **Citations**: export BibTeX / RIS; format references (APA, IEEE, Harvard, Vancouver); import from Zotero/BibTeX. | P1 |

### 13c. Analyse papers

| # | Feature | Pri |
|---|---------|-----|
| 13.7 | **Without AI**: citation network graph, timeline of a topic, top authors / venues / institutions, keyword trends, most-cited papers in your collection. | P1 |
| 13.8 | **With AI**: structured summary of a paper (problem, method, data, results, limitations, future work); comparison table across papers; ask questions about a PDF with page references. | P2 |
| 13.9 | **Research gap finder (AI)**: from a collection, lists open problems and under-studied combinations, each backed by the papers it came from. | P2 |

### 13d. Writing help with plagiarism in mind

| # | Feature | Pri |
|---|---------|-----|
| 13.10 | **Paper structure guide (no AI)**: outlines for research article, review, thesis chapter, proposal (IMRaD etc.), section checklists, journal/conference requirements. | P1 |
| 13.11 | **AI writing assistant (optional)**: helps plan an outline, improve clarity and grammar of your text, and draft a literature-review skeleton from papers in your library. It cites only papers in your library, never invented ones. | P2 |
| 13.12 | **Reference checker**: every citation in your draft is checked against Crossref / OpenAlex / arXiv; missing, wrong or made-up references are flagged. | P1 |
| 13.13 | **Similarity check**: compares your draft with the papers in your library and the sources you used (text overlap and meaning similarity), highlights passages that are too close and suggests quoting and citing or rewriting in your own words. This is a self-check, not a replacement for your university's official plagiarism tool. | P1 |
| 13.14 | **AI-use tracking and disclosure**: marks which parts had AI help and drafts an AI-use statement, since many journals and universities require one. | P2 |
| 13.15 | **Journal / conference finder**: suggests venues from where similar papers were published, with open-access and indexing info; warns about known predatory-journal signs. | P2 |

## 11. Quality and safety

| # | Feature | Pri |
|---|---------|-----|
| 11.1 | **Tests** for every parser with saved sample pages, so a site redesign shows up as a failing test, not as wrong data. | P0 |
| 11.2 | **Disclaimer on every record**: last checked date and link to the official page; always confirm there before applying. | P0 |
| 11.3 | **Backend listens only on localhost** with a per-session token, so other programs and websites cannot call it. | P0 |
