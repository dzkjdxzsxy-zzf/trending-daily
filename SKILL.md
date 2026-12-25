---
name: trending-daily
description: Use when the user asks about GitHub Trending rankings, hot repositories, daily open-source trends, or theme clusters from trending history. Provides a local MCP server and archived JSON data (date, repo, language, stars gained, total stars, theme, description) for querying daily leaders across dates.
---

# trending-daily

这个仓库每天存档 GitHub Trending 日榜：`data/YYYY-MM-DD.json`，并生成中文日报 `docs/YYYY-MM-DD.md`。数据只读、无需 API key、无需联网（查询时）。

## 何时用

- 用户问“今天/某天 GitHub Trending 有哪些项目”
- 用户问“某个项目上过几次榜 / 哪天上过”
- 用户问“最近哪些主题在涨”“按主题看热门项目”
- 用户想搜索某个方向（agent、安全、数据库……）在榜单里出现过的仓库

## 怎么用

### 方式一：MCP server（推荐）

stdio 协议，纯标准库，零依赖：

```json
{"mcpServers": {"trending-daily": {"command": "python", "args": ["scripts/mcp_server.py"]}}}
```

工具：

| 工具 | 作用 | 参数 |
| :--- | :--- | :--- |
| `list_dates` | 列出已存档日期 | 无 |
| `get_trending` | 某天榜单（默认最新一天） | `date?` `theme?` `limit?`（1–50，默认 10） |
| `get_themes` | 某天按主题聚类 | `date?` |
| `search_repos` | 在所有存档里按关键词搜仓库 | `query` `limit?`（默认 20） |
| `get_repo` | 某仓库历史出现记录 | `repo`（`owner/name`） |

### 方式二：直接读数据

- 最新榜单：读 `data/` 下最大的日期文件
- 日报：`docs/YYYY-MM-DD.md`，归档索引 `docs/index.md`
- 每个仓库字段：`repo` `owner` `name` `language` `stars_today` `stars_total` `description` `theme` `rank` `url`

## 主题标签

主题由 `scripts/fetch.py` 的 `classify()` 按关键词打分生成：`AI Agent 与技能`、`安全与情报`、`本地模型与推理`、`垂直数据智能`、`数据与存储`、`前端与界面`、`开发者工具`、`其他`。

## 注意

- `stars_total` 为抓取时刻的总星数；`stars_today` 是当天页面显示的增量。
- 某个日期可能因上游页面暂不可用而缺失；按可用日期回答即可。
- 这是纯数据仓库，没有外网请求、没有写入操作。
