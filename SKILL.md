---
name: ai-wrapped
description: Generate a Spotify/YouTube-style interactive HTML "Year Wrapped" for a developer's GitHub activity and/or local AI coding agents (Claude Code, OpenAI Codex, OMP/oh-my-pi, OpenCode, Devin CLI, Antigravity, Cursor, Kiro, Copilot, etc.). Use when the user asks for "AI Wrapped", "GitHub Wrapped", "coding wrapped", "year in review", or wants a shareable animated HTML summary of their token burn, sessions, models, streaks, and commits.
---

# AI & GitHub Wrapped Skill

Build a single-file, self-contained, animated **Spotify Wrapped–style HTML stories experience** from real local telemetry (AI coding harnesses) and/or GitHub (`gh` CLI).

## 1. Determine Scope & Privacy

Decide which deck(s) the user wants:
- **AI Wrapped** — local agent logs across installed coding harnesses.
- **GitHub Wrapped** — `gh` GraphQL + commit patterns for the target year (default: current year).
- **Both** — two separate self-contained HTML files.

Ask or infer:
- **Language:** Match the user's request language (or English if they mention sharing on X/Twitter).
- **Privacy masking (`--mask-private`):** When sharing publicly (e.g., X/Twitter, blog, team), mask private repository and workspace names as `first + *** + last` (e.g. `my-secret-app` → `m******p`, `aimi` → `a**i`). Never read or include credentials, `.env` files, API keys, or prompt contents — aggregate metadata, token counters, timestamps, models, and tool names only.

## 2. Collect Real Data (Never Fabricate Numbers)

Run the bundled zero-dependency Python scanners (they open SQLite databases strictly in read-only mode `?mode=ro` and never modify any user files):

### A. AI Wrapped
```bash
python3 scripts/scan_ai.py --year 2026 --out /tmp/ai_wrapped.json
```
What `scan_ai.py` extracts accurately:
- **Claude Code** (`~/.claude/projects/**/*.jsonl`): deduplicates streaming chunks by `requestId` / `message.id` so token counts are never inflated; separates main sessions vs. subagents; collects input, output, cache read/write, thinking tokens, models, and tool calls.
- **OpenAI Codex** (`~/.codex/sessions/**/*.jsonl`): takes `max(total_token_usage)` per rollout file (cumulative counter), plus `turn_context` model and `function_call` tool usage.
- **OMP / oh-my-pi** (`~/.omp/agent/sessions/**/*.jsonl`): parses `model_change` and assistant `usage` (tokens + API-equivalent cost).
- **OpenCode** (`~/.local/share/opencode/opencode.db`): reads `session` and `message` tables read-only.
- **Devin CLI** (`~/.local/share/devin/cli/sessions.db`): uses exact `num_tokens_preceding` from `message_nodes.metadata` where available + BPE-aware estimation for output & reasoning (Kimi K3 / SWE-2 family), plus `tool_call_state` and `subagent_heads`.
- **Antigravity (AGY)** (`~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript_full.jsonl`): reads exact `input_tokens`, `cache_read_tokens`, `output_tokens`, and `model` from `PLANNER_RESPONSE` entries (falling back to 1.75× reasoning-summary estimation if counters are absent).
- **Relic detector:** checks for leftover footprints of other harnesses (`~/.cursor`, `~/.kiro`, `~/.copilot`, `~/.kimi-code`, `~/.qwen`, `~/.pi`, `~/.windsurf`, `~/.aider`) so even switched-away tools show up as a "Harnesses Tried" shelf.

### B. GitHub Wrapped
```bash
python3 scripts/scan_github.py --year 2026 --mask-private --out /tmp/github_wrapped.json
```
What `scan_github.py` extracts via `gh`:
- Contribution calendar, active days, longest & current streak, peak day, monthly & weekday breakdowns, YoY comparison vs. previous year.
- Top public repos (commits, PRs, issues, stars, languages) + private repo count & masked names (`a**i`).
- Sampled commit chronotype (hour-of-day in local timezone), commit prefix DNA (`fix`, `feat`, `docs`, etc.), and `Co-Authored-By` AI partners.
- User avatar inlined as a `data:image/jpeg;base64,...` URI (no external image requests needed).

## 3. Build the Interactive HTML Experience

Generate **one self-contained HTML file per Wrapped** (inline CSS, inline JS, embedded JSON data, inline SVG / `data:` avatar, under 500 KB). Load display fonts (`Unbounded`, `Onest`, `JetBrains Mono`) from Google Fonts with clean system fallbacks.

### Design & UX Requirements (Spotify / YouTube Wrapped Craft)
- **8-slide Stories format** with segmented top progress bar, auto-play timer (`Pause` / `Play` / `Replay`), clickable segments, `Back` / `Next` buttons, and keyboard shortcuts (`←`, `→`, `Space`).
- **Distinct mood & palette per slide** driven by an animated HTML5 `<canvas>` backdrop (smoothly lerped mesh gradients + optional constellation particles on AI Wrapped) plus subtle film grain / scanlines.
- **Purposeful motion:** staggered slide-in reveals, animated number counters, rising bar charts, interactive hover tooltips on heatmaps, and a **3D tilt holographic summary card** on the final slide with 3 selectable collectible skins.
- **No `100vh` sizing** and **no overriding host `:root` CSS variables** — use a fixed-height stage (e.g. `max-width: 900px; height: 620px`) scoped to its own container class so it renders cleanly both in standalone browsers and embedded chat iframes.

### Recommended 8-Slide Story Arc
- **AI Wrapped:**
  1. **Intro Cover** — avatar with conic ring, date range, headline chips (total tokens, sessions, harnesses, streak).
  2. **Total Token Burn** — animated counter (e.g. `87.74B`), output tokens translated into books ("≈ 440 copies of War & Peace"), cache hit %, total sessions + subagents, total tool calls.
  3. **Harness Arsenal** — interactive toggle (**By tokens** / **By sessions**) across all active harnesses + "Relics on disk" shelf.
  4. **Model Charts** — top 8–9 models ranked + provider donut chart (Anthropic, OpenAI, Cognition/Devin, DeepSeek, Google, etc.).
  5. **Monthly Trajectory & Records** — monthly bar chart + 3 record cards (peak token day, peak sessions day, heaviest single session).
  6. **Unbroken Streak & 24/7 Rhythm** — interactive daily AI heatmap + 24-hour activity wave showing day/night peaks.
  7. **Agent Tooling & Top Arenas** — top tool calls (`Bash`, `Read`, `Grep`, `Agent`, etc.) + top workspaces (masked if private).
  8. **Collectible 3D Archetype Card** — interactive tilt card with archetype title (e.g., *Swarm Admiral*, *Night Orchestrator*), key stats, and 3 theme skins.

- **GitHub Wrapped:**
  1. **Intro Cover** — avatar, year-in-code headline, key badges.
  2. **Total & YoY Surge** — animated contribution counter, YoY multiplier vs. previous year, private vs. public split.
  3. **Monthly Explosion & Peak Day** — 12-month bar chart + single-day record badge.
  4. **Streak & Full Contribution Heatmap** — 52-week interactive heatmap with streak highlight + weekday power strip.
  5. **Coding Chronotype** — 24-hour radial SVG clock in local timezone + Night/Day/Evening/Morning buckets.
  6. **Top Repos & Stealth Lab** — top public repos + masked private empire + notable new repos.
  7. **Languages & AI Co-Authors** — stacked language bar + `Co-Authored-By` leaderboard + commit prefix DNA.
  8. **Collectible 3D Archetype Card** — interactive tilt card with 3 skins.

## 4. Verify Before Delivering

Always run a quick check before showing the result:
1. Extract `<script>` and verify syntax with `node --check`.
2. If `--mask-private` was requested, assert zero raw private repo names appear anywhere in the HTML.
3. Confirm no `100vh` and no `:root` overrides.

## 5. Deliver Based on Runtime Environment

- **Default (any CLI / IDE / standalone agent):** Save the HTML file to the current working directory (e.g. `./ai-wrapped-2026.html` or `./github-wrapped-2026.html`) and give the user the file path + a one-liner to open it (`open ...` / `xdg-open ...`).
- **Orca Chat UI:** If the `ORCA_CHAT_SCRATCH_DIR` environment variable is set, save the HTML file directly inside `$ORCA_CHAT_SCRATCH_DIR` with a unique filename and render it inline in your reply using:
  `::orca-visual{file="ai-wrapped-2026.html" title="AI Wrapped 2026"}`
- **T3Code Chat UI (or other Chat UIs with inline HTML artifacts):** If you detect you are running inside T3Code Chat UI or another chat surface that renders HTML artifacts inline, render/attach the HTML artifact directly in the chat in addition to providing the saved file path.
