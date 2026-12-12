#!/usr/bin/env python3
"""GitHub Trending 每日抓取器。

零第三方依赖，只用标准库。本地和 GitHub Actions 都能跑。
输出：
  data/YYYY-MM-DD.json   当日结构化数据
  README.md              自动渲染的最新榜单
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
                "url": f"https://github.com/{repo}",
            }
        )
    return rows


def render_readme(today: str, repos: list[dict], history: list[str]) -> str:
    n = len(repos)
    total_gain = sum(r["stars_today"] for r in repos)
    top = repos[0] if repos else None

    lines = [
        '<div align="center">',
        "",
        "# GitHub Trending · 每日榜",
        "",
        f"**{today}** ｜ 收录 {n} 个项目 ｜ 今日合计 **+{total_gain:,}** star",
        "",
        '<a href="https://github.com/dzkjdxzsxy-zzf/trending-daily/actions"><img src="https://img.shields.io/badge/updated-daily-58a6ff?style=flat-square" /></a>',
        '<img src="https://img.shields.io/github/last-commit/dzkjdxzsxy-zzf/trending-daily?style=flat-square&color=58a6ff" />',
        "",
        "</div>",
        "",
        "> 每天 UTC 00:30 自动抓取 github.com/trending 日榜，结构化存档，历史可在 `data/` 查看。",
        "",
        "---",
        "",
        "## 今日榜单",
        "",
        "| # | 项目 | 语言 | 今日 | 总星 | 一句话 |",
        "| :-: | :--- | :--- | ---: | ---: | :--- |",
    ]

    for r in repos:
        lang = LANG_DISPLAY.get(r["language"], r["language"]) or "—"
        desc = r["description"].replace("|", "\\|")
        if len(desc) > 110:
            desc = desc[:107] + "…"
        lines.append(
            f'| {r["rank"]} | [**{r["name"]}**]({r["url"]})<br/><sub>{r["owner"]}</sub> '
            f'| {lang} | +{r["stars_today"]:,} | {r["stars_total"]:,} | {desc} |'
        )

    lines += [
        "",
        "---",
        "",
        "## 本周回顾",
        "",
    ]
    if history:
        for d in history[-7:][::-1]:
            lines.append(f"- [{d}](data/{d}.json)")
    else:
        lines.append("- 暂无历史数据")

    lines += [
        "",
        "---",
        "",
        '<div align="center">',
        "<sub>数据来源 github.com/trending ｜ 自动更新，无需人工干预</sub>",
        "</div>",
        "",
    ]
    return "\n".join(lines)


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

    print(f"OK {today}: {len(repos)} repos, +{payload['total_stars_today']:,} stars")
    if repos:
        print(f"top1: {repos[0]['repo']} (+{repos[0]['stars_today']:,})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
