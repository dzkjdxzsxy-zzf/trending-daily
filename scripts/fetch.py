#!/usr/bin/env python3
"""GitHub Trending 每日抓取器。

零第三方依赖，只用标准库。本地和 GitHub Actions 都能跑。
输出：
  data/YYYY-MM-DD.json   当日结构化数据（含主题分类）
  README.md              自动渲染的最新榜单 + 主题聚类视图
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DOCS_DIR = ROOT / "docs"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

LANG_DISPLAY = {
    "JavaScript": "JavaScript",
    "TypeScript": "TypeScript",
    "Python": "Python",
    "Rust": "Rust",
    "Go": "Go",
    "C++": "C++",
    "C": "C",
    "Java": "Java",
    "Kotlin": "Kotlin",
    "Swift": "Swift",
    "Lua": "Lua",
    "Zig": "Zig",
    "Shell": "Shell",
    "HTML": "HTML",
    "CSS": "CSS",
    "Jupyter Notebook": "Jupyter",
    "Vue": "Vue",
    "Svelte": "Svelte",
    "Dart": "Dart",
    "C#": "C#",
    "PHP": "PHP",
    "Ruby": "Ruby",
}

# 主题分类规则：顺序即优先级（同分时排前的胜出）。
# 关键词全部小写，匹配对象是 "仓库名 + 描述"。
THEME_RULES: list[tuple[str, list[str]]] = [
    (
        "安全与情报",
        [
            "security", "pentest", "pentester", "pentesting", "penetration",
            "vulnerability", "exploit", "osint", "audit", "ctf", "malware",
            "intrusion",
        ],
    ),
    (
        "AI Agent 与技能",
        [
            "agent", "skill", "mcp", "context window", "prompt",
            "coding-agent", "coding agent", "multi-agent", "workflow",
        ],
    ),
    (
        "本地模型与推理",
        [
            "llm", "inference", "ollama", "hardware", "provider",
            "quantization", "gguf", "local-first",
        ],
    ),
    (
        "垂直数据智能",
        [
            "finance", "financial", "market", "trading", "geopolitics",
            "intelligence", "risk", "health", "medical", "weather",
        ],
    ),
    (
        "数据与存储",
        [
            "database", "sql", "sqlite", "postgres", "redis", "storage",
            "vector", "index", "search engine",
        ],
    ),
    (
        "前端与界面",
        [
            "ui", "frontend", "react", "vue", "svelte", "css",
            "component", "design system", "dashboard",
        ],
    ),
    (
        "开发者工具",
        [
            "cli", "sdk", "framework", "editor", "git", "terminal",
            "compiler", "runtime", "debugger", "build tool",
        ],
    ),
]

OTHER_THEME = "其他"


# 安全主题权重略高：安全类描述通常会同时提到 agent/skill 等词，
# 不加权会被归到 "AI Agent 与技能"。
THEME_WEIGHTS = {"安全与情报": 1.5}


def classify(repo: str, description: str) -> str:
    """按关键词打分归类（词边界匹配，允许复数）；同分时按 THEME_RULES 顺序优先。"""
    text = f"{repo} {description}".lower()
    best_theme, best_score = OTHER_THEME, 0.0
    for theme, keywords in THEME_RULES:
        hits = sum(
            1 for kw in keywords if re.search(r"\b" + re.escape(kw) + r"s?\b", text)
        )
        score = hits * THEME_WEIGHTS.get(theme, 1.0)
        if score > best_score:
            best_theme, best_score = theme, score
    return best_theme


def fetch(since: str = "daily") -> str:
    url = f"https://github.com/trending?since={since}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read().decode("utf-8", "ignore")


def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse(html: str, since: str) -> list[dict]:
    rows: list[dict] = []
    blocks = re.findall(r'<article class="Box-row">(.*?)</article>', html, re.S)
    for block in blocks:
        m_repo = re.search(r'<h2[^>]*>\s*<a[^>]*href="/([^"]+)"', block)
        if not m_repo:
            continue
        repo = m_repo.group(1).split("?")[0].strip()

        m_desc = re.search(r'<p class="col-9[^"]*">\s*(.*?)\s*</p>', block, re.S)
        desc = clean(m_desc.group(1)) if m_desc else ""

        m_lang = re.search(r'itemprop="programmingLanguage">(.*?)<', block)
        lang = m_lang.group(1).strip() if m_lang else ""

        m_today = re.search(r"([\d,]+)\s*stars\s+" + re.escape(since), block)
        if not m_today:
            m_today = re.search(r"([\d,]+)\s*stars\s*today", block)
        stars_today = int(re.sub(r"[^\d]", "", m_today.group(1))) if m_today else 0

        m_total = re.search(
            r'href="/' + re.escape(repo) + r'/stargazers"[^>]*>(.*?)</a>', block, re.S
        )
        stars_total = 0
        if m_total:
            num = re.search(r"([\d,]+)", clean(m_total.group(1)))
            if num:
                stars_total = int(re.sub(r"[^\d]", "", num.group(1)))

        rows.append(
            {
                "rank": len(rows) + 1,
                "repo": repo,
                "owner": repo.split("/")[0],
                "name": repo.split("/")[-1],
                "language": lang,
                "stars_today": stars_today,
                "stars_total": stars_total,
                "description": desc,
                "theme": classify(repo, desc),
                "url": f"https://github.com/{repo}",
            }
        )
    return rows


def group_by_theme(repos: list[dict]) -> list[dict]:
    """按主题聚合，按主题内合计今日 star 降序。"""
    groups: dict[str, dict] = {}
    for r in repos:
        theme = r.get("theme") or classify(r["repo"], r["description"])
        g = groups.setdefault(theme, {"theme": theme, "count": 0, "stars_today": 0, "repos": []})
        g["count"] += 1
        g["stars_today"] += r["stars_today"]
        g["repos"].append(r)
    result = list(groups.values())
    result.sort(key=lambda g: -g["stars_today"])
    return result


def render_readme(today: str, repos: list[dict], history: list[str]) -> str:
    n = len(repos)
    total_gain = sum(r["stars_today"] for r in repos)

    lines = [
        '<div align="center">',
        "",
        "# GitHub Trending · 每日榜",
        "",
        f"**{today}** ｜ 收录 {n} 个项目 ｜ 今日合计 **+{total_gain:,}** star",
        "",
        '<a href="https://github.com/dzkjdxzsxy-zzf/trending-daily/actions"><img src="https://img.shields.io/badge/updated-daily-58a6ff?style=flat-square" /></a>',
        '<img src="https://img.shields.io/github/last-commit/dzkjdxzsxy-zzf/trending-daily?style=flat-square&color=58a6ff" />',
        '<a href="https://dzkjdxzsxy-zzf.github.io/trending-daily/"><img src="https://img.shields.io/badge/online-docs-58a6ff?style=flat-square" /></a>',
        "",
        "</div>",
        "",
        "> 每天自动抓取 github.com/trending 日榜，结构化存档：历史 JSON 在 `data/`，每日简报在 `docs/`。",
        "> 每项带主题标签，按主题聚合的视图见下方「主题聚类」；Agent 可通过 MCP server 或 `SKILL.md` 查询。",
        "",
        "---",
        "",
        "## 今日榜单",
        "",
        "| # | 项目 | 语言 | 今日 | 总星 | 主题 | 一句话 |",
        "| :-: | :--- | :--- | ---: | ---: | :--- | :--- |",
    ]

    for r in repos:
        lang = LANG_DISPLAY.get(r["language"], r["language"]) or "—"
        desc = r["description"].replace("|", "\\|")
        if len(desc) > 110:
            desc = desc[:107] + "…"
        theme = r.get("theme", "其他")
        lines.append(
            f'| {r["rank"]} | [**{r["name"]}**]({r["url"]})<br/><sub>{r["owner"]}</sub> '
            f'| {lang} | +{r["stars_today"]:,} | {r["stars_total"]:,} | {theme} | {desc} |'
        )

    # 主题聚类视图
    groups = group_by_theme(repos)
    lines += [
        "",
        "---",
        "",
        "## 主题聚类",
        "",
        "| 主题 | 项目数 | 今日 +star | 项目 |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for g in groups:
        names = "、".join(f'[{r["repo"]}]({r["url"]})' for r in g["repos"])
        lines.append(f'| **{g["theme"]}** | {g["count"]} | +{g["stars_today"]:,} | {names} |')

    lines += [
        "",
        "---",
        "",
        "## 最近 7 天",
        "",
    ]
    if history:
        for d in history[-7:][::-1]:
            lines.append(f"- [{d}](docs/{d}.md) · [JSON](data/{d}.json)")
        if len(history) > 7:
            lines.append("")
            lines.append("> 完整归档：[docs/index.md](docs/index.md)")
    else:
        lines.append("- 暂无历史数据")

    lines += [
        "",
        "---",
        "",
        "## MCP Server",
        "",
        "本仓库的数据也可作为 MCP server 给 agent 查询（stdio，纯标准库）：",
        "",
        "```json",
        "{\"mcpServers\":{\"trending-daily\":{\"command\":\"python\",\"args\":[\"scripts/mcp_server.py\"]}}}",
        "```",
        "",
        "也可以把本仓库作为 Agent Skill 使用，见 [SKILL.md](SKILL.md)。",
        "",
        "---",
        "",
        '<div align="center">',
        "<sub>数据来源 github.com/trending ｜ 自动更新，无需人工干预</sub>",
        "</div>",
        "",
    ]
    return "\n".join(lines)


def render_digest(data: dict) -> str:
    """把单日数据渲染成一份可直接阅读的日报（docs/YYYY-MM-DD.md）。"""
    date = data.get("date", "")
    repos = data.get("repositories", [])
    for r in repos:
        r["theme"] = r.get("theme") or classify(r["repo"], r.get("description", ""))
    total = sum(r.get("stars_today", 0) for r in repos)

    lines = [
        f"# GitHub Trending 日报 · {date}",
        "",
        f"> 收录 **{len(repos)}** 个项目 ｜ 今日合计 **+{total:,}** star ｜ 数据来源 github.com/trending 日榜",
        "",
        "[← 返回排行榜](https://github.com/dzkjdxzsxy-zzf/trending-daily) · "
        "[全部历史](https://dzkjdxzsxy-zzf.github.io/trending-daily/) · "
        f"[原始 JSON](https://github.com/dzkjdxzsxy-zzf/trending-daily/blob/main/data/{date}.json)",
        "",
        "---",
        "",
        "## 今日榜单",
        "",
        "| # | 项目 | 语言 | 今日 +star | 总星 | 主题 | 一句话 |",
        "| :-: | :--- | :--- | ---: | ---: | :--- | :--- |",
    ]
    for r in repos:
        lang = LANG_DISPLAY.get(r.get("language", ""), r.get("language", "")) or "—"
        desc = r.get("description", "").replace("|", "\\|")
        if len(desc) > 140:
            desc = desc[:137] + "…"
        lines.append(
            f'| {r.get("rank", "")} | [**{r["name"]}**]({r["url"]})<br/><sub>{r["owner"]}</sub> '
            f'| {lang} | +{r["stars_today"]:,} | {r.get("stars_total", 0):,} | {r["theme"]} | {desc} |'
        )

    groups = group_by_theme(repos)
    lines += [
        "",
        "---",
        "",
        "## 主题聚类",
        "",
        "| 主题 | 项目数 | 今日 +star | 项目 |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for g in groups:
        names = "、".join(f'[{r["repo"]}]({r["url"]})' for r in g["repos"])
        lines.append(f'| **{g["theme"]}** | {g["count"]} | +{g["stars_today"]:,} | {names} |')

    lines += [
        "",
        "---",
        "",
        "<sub>由 trending-daily 自动生成</sub>",
        "",
    ]
    return "\n".join(lines)


def rebuild_docs() -> int:
    """根据 data/ 下的所有存档重建 docs/ 日报与索引。"""
    DOCS_DIR.mkdir(exist_ok=True)
    rows = []
    for p in sorted(DATA_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        (DOCS_DIR / f"{p.stem}.md").write_text(render_digest(d), encoding="utf-8")
        rows.append(
            (p.stem, d.get("count", len(d.get("repositories", []))), d.get("total_stars_today", 0))
        )

    lines = [
        "# GitHub Trending 每日简报 · 归档",
        "",
        f"共 **{len(rows)}** 天记录 ｜ 最新：{rows[-1][0] if rows else '—'}",
        "",
        "[← 返回排行榜](https://github.com/dzkjdxzsxy-zzf/trending-daily)",
        "",
        "| 日期 | 项目数 | 今日 +star | 链接 |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for date, count, total in reversed(rows):
        lines.append(
            f"| {date} | {count} | +{total:,} | [简报]({date}.md) · "
            f"[JSON](https://github.com/dzkjdxzsxy-zzf/trending-daily/blob/main/data/{date}.json) |"
        )
    lines += ["", "---", "", "<sub>由 trending-daily 自动生成</sub>", ""]
    (DOCS_DIR / "index.md").write_text("\n".join(lines), encoding="utf-8")
    return len(rows)


def main() -> int:
    since = sys.argv[1] if len(sys.argv) > 1 else "daily"
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    try:
        html = fetch(since)
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"fetch failed: {exc}", file=sys.stderr)
        return 1

    repos = parse(html, since)
    if not repos:
        print("parse produced 0 repositories", file=sys.stderr)
        return 1

    DATA_DIR.mkdir(exist_ok=True)
    payload = {
        "date": today,
        "since": since,
        "count": len(repos),
        "total_stars_today": sum(r["stars_today"] for r in repos),
        "repositories": repos,
    }
    (DATA_DIR / f"{today}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    history = sorted(p.stem for p in DATA_DIR.glob("*.json"))
    (ROOT / "README.md").write_text(
        render_readme(today, repos, history), encoding="utf-8"
    )
    day_count = rebuild_docs()

    print(f"OK {today}: {len(repos)} repos, +{payload['total_stars_today']:,} stars; docs rebuilt ({day_count} days)")
    if repos:
        print(f"top1: {repos[0]['repo']} (+{repos[0]['stars_today']:,})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
