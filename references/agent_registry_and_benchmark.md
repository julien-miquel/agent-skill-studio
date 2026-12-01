# Positionnement Google Cloud & Benchmark des Skill Viewers (`SKILL.md`)

Lorsqu'une organisation remplace des *Workflow Agents* historiques (canevas visuel nœud-par-nœud) par des **Agent Skills** au standard ouvert **`agentskills.io`** (`SKILL.md` + `scripts/` + `references/` + `assets/`), la logique procédurale est stockée dans des archives `.zip` versionnées. Ce guide résume l'architecture recommandée sur Google Cloud et les résultats du benchmark technique mené sur les outils existants.

---

## 1. Architecture cible recommandée sur Google Cloud

Google Cloud répartit la gestion et la visualisation des skills sur **3 surfaces natives**, complétées au besoin par ce portail Cloud Run pour le rendu graphique métier :

| Besoin / Persona | Brique Google Cloud recommandée | Rôle exact |
| :--- | :--- | :--- |
| **Gouvernance IT / CISO & Catalogue central** | **Agent Registry > Skills** (`agentregistry.googleapis.com`) | Catalogue Console GCP mono- ou multi-projets, identifiants `urn:skill:...`, révisions immuables (`SkillRevision`), cycle de vie (`DRAFT`, `ACTIVE`, `DISABLED`, `DEPRECATED`, `DECOMMISSIONED`), CMEK (`us`/`eu`), IAM (`roles/agentregistry.viewer`) et scan de sécurité bloquant (`ENABLED_BLOCKING`). |
| **Édition & Utilisation Métier (No-Code)** | **Menu `Skills` dans Gemini Enterprise** (+ *Workflow Builder*) | Création assistée, import `.zip` / `SKILL.md`, invocation `/nom-du-skill` ou déclenchement automatique, et revue des mises à jour sur les skills partagés. |
| **Développement Pro-Code & Debug** | **ADK Web UI (`adk web`) + `SkillToolset`** | Graphe structurel `Agent -> SkillToolset -> Skills -> scripts/references/tools` et inspection temps réel des appels `list_skills`, `load_skill`, `run_skill_script`. |
| **Flowchart Métier « Boîte Blanche »** | **Portail `skill-viewer` sur Cloud Run + IAP** | Lit les bundles gouvernés d'Agent Registry (`?alt=media`) ou d'un dépôt Git et génère automatiquement le diagramme de flux interactif (`OUI`/`SINON`, outils MCP, sous-skills, garde-fous, validations humaines). |

### Documentation publique Google Cloud de référence
- Gérer les skills dans Agent Registry : `https://docs.cloud.google.com/agent-registry/manage-skills`
- Architecture des skills Agent Registry : `https://docs.cloud.google.com/agent-registry/skills-architecture`
- Créer et gérer des skills dans Gemini Enterprise : `https://docs.cloud.google.com/gemini/enterprise/docs/skills`
- Spécification ouverte Agent Skills : `https://agentskills.io/specification`

---

## 2. Synthèse du benchmark technique (4 options testées sur le même bundle `SKILL.md`)

| Critère vérifié | **Portail Cloud Run (`skills/skill-viewer`)** | **SkillScope** (`app.html` v1.0) | **`tylerho5/skill-viewer`** | **`SpillwaveSolutions/skills_viewer`** (v0.1.0) |
| :--- | :--- | :--- | :--- | :--- |
| **Flowchart procédural interne** | **Oui** (SVG natif sans CDN + export Mermaid) | **Bugué sur `IF/ELSE` multi-étapes** (inverse la 2e sous-étape `IF` en `else`) | **Non** (graphe inter-fichiers uniquement) | **Non** (`diagramGenerator.ts` affiche seulement 3 boîtes d'inventaire fichiers) |
| **Outils MCP / ADK / Scripts Python** | **Détectés nativement** (`bigquery_*`, `sap_*`, `build_custom_dashboard`, `scripts/*.py`) | **Non détectés** (whitelist figée sur 14 outils internes Claude Code) | **Non détectés** (même whitelist figée) | **Scripts listés**, 0 outil MCP dans le graphe |
| **Délégation sous-skills (`@skill`, `load_skill`)** | **Oui** (`build_dependency_graph`) | **Partiel** (`/slash` uniquement) | **Non** (exige la syntaxe `plugin:skill`) | **Non** |
| **Validation quotas Agent Registry** | **Oui** (`ZIP <= 500 Ko`, `<= 10 Mo` décompressé, `SKILL.md` exact) | **Non** (barème orienté `allowed-tools` / `hooks` Claude) | **Partiel** (âge et nombre de mots) | **Partiel** (orienté `~/.claude/skills`) |
| **Conformité CSP stricte (`connect-src 'none'`)** | **100 % autonome (0 CDN externe)** | **Non** (`cdn.tailwindcss.com`, `jsdelivr`, `fontshare`) | Serveur Node local requis | Build natif Rust / Tauri + WebKitGTK requis |
