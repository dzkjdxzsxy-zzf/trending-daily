#!/usr/bin/env python3
"""trending-daily MCP server（stdio，零第三方依赖）。

协议：JSON-RPC 2.0，每行一个 JSON 消息，走 stdin/stdout。
读取仓库 data/YYYY-MM-DD.json 存档，向后兼容没有 theme 字段的旧数据。

工具：
  list_dates    已存档的日期
  get_trending  某天榜单（可按主题过滤、限制条数）
  get_themes    某天按主题聚类的视图
  search_repos  在所有存档中按关键词搜仓库
  get_repo      某个仓库在历史榜单中的出现记录
"""
from __future__ import annotations

import json
import pathlib
import sys

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
DATA_DIR = ROOT / "data"

sys.path.insert(0, str(SCRIPTS_DIR))
import fetch as trend  # noqa: E402  (复用 classify / group_by_theme / DATA_DIR)


def log(msg: str) -> None:
    print(f"[trending-daily-mcp] {msg}", file=sys.stderr, flush=True)


def load_dates() -> list[str]:
    return sorted(p.stem for p in DATA_DIR.glob("*.json"))


def load_day(date: str) -> dict | None:
    path = DATA_DIR / f"{date}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log(f"failed to load {path}: {exc}")
        return None


def latest_date() -> str | None:
    dates = load_dates()
    return dates[-1] if dates else None


def ensure_theme(repo: dict) -> str:
    return repo.get("theme") or trend.classify(repo["repo"], repo.get("description", ""))


def tool_get_trending(args: dict) -> dict:
    date = args.get("date") or latest_date()
    if not date:
        return {"error": "没有可用的数据"}
    data = load_day(date)
    if data is None:
        return {"error": f"没有 {date} 的数据，可用日期: {load_dates()}"}

    repos = data.get("repositories", [])
    theme = args.get("theme")
    if theme:
        repos = [r for r in repos if ensure_theme(r) == theme]

    limit = args.get("limit", 10)
    try:
        limit = max(1, min(50, int(limit)))
    except (TypeError, ValueError):
        limit = 10

    return {
        "date": date,
        "since": data.get("since", "daily"),
        "total_stars_today": data.get("total_stars_today", 0),
        "count": len(repos[:limit]),
        "repositories": repos[:limit],
    }


def tool_get_themes(args: dict) -> dict:
    date = args.get("date") or latest_date()
    if not date:
        return {"error": "没有可用的数据"}
    data = load_day(date)
    if data is None:
        return {"error": f"没有 {date} 的数据，可用日期: {load_dates()}"}

    repos = data.get("repositories", [])
    for r in repos:
        r["theme"] = ensure_theme(r)
    groups = trend.group_by_theme(repos)
    return {
        "date": date,
        "themes": [
            {
                "theme": g["theme"],
                "count": g["count"],
                "stars_today": g["stars_today"],
                "repos": [r["repo"] for r in g["repos"]],
            }
            for g in groups
        ],
    }


def tool_search_repos(args: dict) -> dict:
    query = (args.get("query") or "").strip().lower()
    if not query:
        return {"error": "query 不能为空"}
    try:
        limit = max(1, min(50, int(args.get("limit", 20))))
    except (TypeError, ValueError):
        limit = 20

    hits: dict[str, dict] = {}
    for date in reversed(load_dates()):
        data = load_day(date)
        if not data:
            continue
        for r in data.get("repositories", []):
            haystack = " ".join(
                [r.get("repo", ""), r.get("description", ""), ensure_theme(r)]
            ).lower()
            if query not in haystack:
                continue
            key = r["repo"]
            if key not in hits:
                hits[key] = {
                    "repo": key,
                    "description": r.get("description", ""),
                    "theme": ensure_theme(r),
                    "url": r.get("url", f"https://github.com/{key}"),
                    "last_seen": date,
                    "times": 0,
                    "best_stars_today": 0,
                }
            hits[key]["times"] += 1
            hits[key]["best_stars_today"] = max(
                hits[key]["best_stars_today"], r.get("stars_today", 0)
            )
            if len(hits) >= limit:
                break
        if len(hits) >= limit:
            break

    results = sorted(hits.values(), key=lambda h: h["last_seen"], reverse=True)
    return {"query": query, "count": len(results), "results": results[:limit]}


def tool_get_repo(args: dict) -> dict:
    name = (args.get("repo") or "").strip().lower()
    if not name:
        return {"error": "repo 不能为空（格式 owner/name）"}
    records = []
    for date in reversed(load_dates()):
        data = load_day(date)
        if not data:
            continue
        for r in data.get("repositories", []):
            if r.get("repo", "").lower() == name:
                records.append(
                    {
                        "date": date,
                        "rank": r.get("rank"),
                        "stars_today": r.get("stars_today"),
                        "stars_total": r.get("stars_total"),
                        "language": r.get("language", ""),
                        "theme": ensure_theme(r),
                        "description": r.get("description", ""),
                    }
                )
    if not records:
        return {"error": f"榜单历史中没有找到 {args.get('repo')}"}
    return {"repo": args.get("repo"), "appearances": records}


TOOLS = [
    {
        "name": "list_dates",
        "description": "列出本地已存档的 GitHub Trending 日期（YYYY-MM-DD）。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_trending",
        "description": "获取某一天的 GitHub Trending 榜单。不传 date 返回最新一天；可按主题过滤、限制返回条数。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "YYYY-MM-DD，缺省为最新"},
                "theme": {
                    "type": "string",
                    "description": "按主题过滤，例如 'AI Agent 与技能'、'安全与情报'",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_themes",
        "description": "获取某一天榜单按主题聚类的视图：每个主题的项目数、今日 star 合计、包含的仓库。",
        "inputSchema": {
            "type": "object",
            "properties": {"date": {"type": "string", "description": "YYYY-MM-DD，缺省为最新"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "search_repos",
        "description": "在所有已存档的榜单数据中按关键词搜索仓库（匹配仓库名、描述、主题）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_repo",
        "description": "查询某个仓库在历史榜单中的出现记录（日期、排名、当日新增 star、总 star）。",
        "inputSchema": {
            "type": "object",
            "properties": {"repo": {"type": "string", "description": "owner/name"}},
            "required": ["repo"],
            "additionalProperties": False,
        },
    },
]

HANDLERS = {
    "get_trending": tool_get_trending,
    "get_themes": tool_get_themes,
    "search_repos": tool_search_repos,
    "get_repo": tool_get_repo,
}


def call_tool(name: str, arguments: dict) -> dict:
    try:
        if name == "list_dates":
            return {"dates": load_dates()}
        handler = HANDLERS.get(name)
        if handler is None:
            return {"error": f"未知工具: {name}"}
        return handler(arguments or {})
    except Exception as exc:  # noqa: BLE001
        log(f"tool {name} failed: {exc}")
        return {"error": f"{type(exc).__name__}: {exc}"}


def tool_result(payload: dict) -> dict:
    is_error = "error" in payload and len(payload) == 1
    return {
        "content": [
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
        ],
        "isError": is_error,
    }


def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "trending-daily", "version": "1.0.0"},
        }
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    if method == "notifications/initialized":
        return None  # 通知无需响应

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name", "")
        arguments = params.get("arguments") or {}
        payload = call_tool(name, arguments)
        return {"jsonrpc": "2.0", "id": msg_id, "result": tool_result(payload)}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": []}}

    if msg_id is None:
        return None  # 未知通知，忽略

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    log(f"started, data dir: {DATA_DIR}, {len(load_dates())} day(s)")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(msg)
        if response is not None:
            send(response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
