# AI & GitHub Wrapped — Agent Skill

Turn your real **GitHub activity** and **local AI coding agent logs** into a Spotify/YouTube-style interactive HTML Wrapped — complete with animated stories, heatmaps, radial clocks, model leaderboards, and a 3D holographic archetype card you can screenshot for X/Twitter.

Works with **any coding agent** (Claude Code, OpenAI Codex, OpenCode, OMP / oh-my-pi, Devin CLI, Antigravity, Cursor, T3Code, Orca).

## What It Scans

### AI Wrapped (`scripts/scan_ai.py`)
Reads local session logs strictly **read-only** (never sends data anywhere, never reads secrets):
- **Claude Code** (`~/.claude/projects/**/*.jsonl`) — deduplicated by `requestId`, main sessions + subagents, cache hit rate, thinking tokens, tool calls.
- **OpenAI Codex** (`~/.codex/sessions/**/*.jsonl`) — rollout token usage, reasoning tokens, models, tool calls.
- **OMP / oh-my-pi** (`~/.omp/agent/sessions/**/*.jsonl`) — tokens, models, API-equivalent cost.
- **OpenCode** (`~/.local/share/opencode/opencode.db`) — sessions, messages, models, tokens.
- **Devin CLI** (`~/.local/share/devin/cli/sessions.db`) — exact `num_tokens_preceding` + BPE-aware output/reasoning estimation (SWE-2 / Kimi K3), tool calls, subagents.
- **Antigravity (AGY)** (`~/.gemini/antigravity-cli/brain/*/.../transcript_full.jsonl`) — exact `input_tokens`, `cache_read_tokens`, `output_tokens`, and models.
- **Relics detector** — spots configs/hooks left behind by Cursor, Kiro Code, GitHub Copilot, Kimi Code, Qwen Code, Pi, Windsurf, Aider.

### GitHub Wrapped (`scripts/scan_github.py`)
Uses your authenticated `gh` CLI:
- Year-over-year surge, full 52-week heatmap, longest streak, peak day, monthly & weekday breakdowns.
- 24-hour coding chronotype (local timezone), commit prefix DNA, `Co-Authored-By` AI partners.
- **Built-in privacy masking (`--mask-private`)**: turns private repo names into `a**i` so your Wrapped is safe to post publicly.

## Install

```bash
npx skills add szarkans/ai-wrapped
```

Or clone directly into your agent's skills directory (`~/.agents/skills/ai-wrapped`, `~/.claude/skills/ai-wrapped`, etc.).

## Usage

Just ask your agent:
- *"Make my AI Wrapped 2026"*
- *"Make my GitHub Wrapped 2026 in English and mask private repos"*
- *"Build both GitHub & AI Wrapped for Twitter"*

By default it generates standalone, self-contained HTML files you can open in any browser. If your agent is running inside **Orca Chat UI** or **T3Code Chat UI**, it renders the interactive Wrapped directly inline in chat.

## License

MIT
