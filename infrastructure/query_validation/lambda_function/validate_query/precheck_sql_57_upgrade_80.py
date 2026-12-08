# -*- coding: utf-8 -*-
"""
MySQL 5.7.12 -> 8.0.42 迁移：浅层文本预检查（drop-in 替换 check_for_keywords）
==============================================================================
定位：只做纯文本、无状态的粗筛。不碰 sql_mode 语义、不碰数据、不连库。
后续由 8.0.42 临时库的 SELECT STATEMENT_DIGEST_TEXT(%s) 做权威语法判定。

因此本层只保留两类，且这两类分工明确：

  PARSE_FATAL   8.0 上解析即失败。digest 步骤同样能发现 -> 本层命中可直接短路，
                省一次临时库调用。
  RUNTIME_FATAL 8.0 上能正常解析、但执行必失败。**digest 查不出来**
                （它返回的 digest 文本是好的）-> 本层是唯一防线，必须兜住。

这两类之外的一切（utf8 别名、int(11)、SQL_CALC_FOUND_ROWS、LOCK IN SHARE MODE、
zero date、ONLY_FULL_GROUP_BY …）在 8.0.42 上都仍然可用或只告警，不属于本轮范围。
"""
from __future__ import annotations

import re

# ── 8.0 相对 5.7.12 新增的保留字（5.7.12 里这些词都还能当标识符用）──
RESERVED_80_NEW = frozenset("""
cube cume_dist dense_rank empty except first_value function generated grouping
groups json_table lag last_value lateral lead nth_value ntile of over percent_rank
rank recursive row_number system window
""".split())

# ── 去噪：字符串/注释/反引号 → 等长空格；/*!...*/ 保留内容（8.0 会执行）──
_NOISE = re.compile(r"""
      '(?:[^'\\]|\\.|'')*(?:'|\Z)
    | "(?:[^"\\]|\\.|"")*(?:"|\Z)
    | `(?:[^`]|``)*(?:`|\Z)
    | /\*![\s\S]*?\*/
    | /\*[\s\S]*?\*/
    | --(?=[\s\x00-\x1f]|\Z)[^\n]*
    | \#[^\n]*
""", re.X)

_TOK = re.compile(r"[A-Za-z_$][A-Za-z_0-9$]*|\d+(?:\.\d+)?|[()]|.")


def _denoised(sql: str) -> str:
    return _NOISE.sub(
        lambda m: m.group(0)[3:-2] if m.group(0).startswith("/*!") else re.sub(r"[^\n]", " ", m.group(0)),
        sql or "")


def _is_syntax_use(w: str, prev: str, nxt: str, nxt2: str) -> bool:
    """保留字此处是合法语法关键字 / 无需引号的位置 -> 不算问题。

    漏掉任何一条都会把合法的窗口函数 SQL 判成 BLOCKER，这是本层最主要的误报来源。
    """
    if nxt == "(":
        return True                                   # RANK(...) OVER (...)
    if prev == ".":
        return True                                   # 官方例外：限定名点号后必为标识符
    if w == "of" and prev in ("update", "share"):
        return True                                   # FOR UPDATE OF t
    if w == "over" and prev == ")":
        return True
    if w == "recursive" and prev == "with":
        return True                                   # WITH RECURSIVE
    if w == "window" and nxt2 == "as":
        return True                                   # WINDOW w AS (...)
    if w == "generated" and nxt in ("always", "("):
        return True
    if w == "except" and nxt in ("select", "(", "all", "distinct"):
        return True
    if w == "groups" and (nxt in ("between", "unbounded", "current") or nxt.isdigit()):
        return True
    if w == "partition" and (nxt == "by" or nxt2 == "values"):
        return True
    if w in ("stored", "virtual") and prev == ")":
        return True
    if w == "function" and prev in ("create", "drop", "alter", "show", "declare"):
        return True
    if w == "get" and nxt == "diagnostics":
        return True
    return False


# ── PARSE_FATAL：8.0 解析即失败 ──
_GROUPBY_SORT = re.compile(
    r"\bGROUP\s+BY\b(?:(?!\bORDER\s+BY\b|\bLIMIT\b|\bWINDOW\b|\bUNION\b|;)[\s\S])*?\b(?:ASC|DESC)\b", re.I)

PARSE_FATAL = [
    ("M8-GROUPBY-SORT", _GROUPBY_SORT,
     "GROUP BY ... ASC/DESC 语法在 8.0 已移除"),
    ("M8-PROC-ANALYSE", re.compile(r"\bPROCEDURE\s+ANALYSE\b", re.I),
     "PROCEDURE ANALYSE() 在 8.0 已移除"),
    ("M8-GRANT-IDENT-BY", re.compile(r"\bGRANT\b(?:(?!;)[\s\S]){0,300}?\bIDENTIFIED\s+BY\b", re.I),
     "GRANT ... IDENTIFIED BY 在 8.0 已移除，需拆成 CREATE USER + GRANT"),
    ("M8-IDENT-BY-PASSWORD", re.compile(r"\bIDENTIFIED\s+BY\s+PASSWORD\b", re.I),
     "IDENTIFIED BY PASSWORD 在 8.0 已移除，改用 IDENTIFIED WITH ... AS '<hash>'"),
]

# ── RUNTIME_FATAL：8.0 能解析、执行必失败（digest 查不出来）──
RUNTIME_FATAL = [
    ("M8-SYSVAR-TX", re.compile(r"@@\s*(?:session\.|global\.|local\.)?(?:tx_isolation|tx_read_only)\b", re.I),
     "8.0 已移除 @@tx_isolation / @@tx_read_only（改 transaction_isolation / transaction_read_only）"),
    ("M8-FUNC-REMOVED", re.compile(r"\b(PASSWORD|OLD_PASSWORD|ENCRYPT|ENCODE|DECODE|DES_ENCRYPT|DES_DECRYPT)\s*\(", re.I),
     "该内置函数在 8.0 已移除（1305 FUNCTION does not exist）"),
    ("M8-SYSVAR-QCACHE", re.compile(r"@@\s*(?:session\.|global\.|local\.)?query_cache_\w+", re.I),
     "query cache 整套在 8.0 已移除，@@query_cache_* 变量不存在"),
    ("M8-SYSVAR-INNODB-FMT", re.compile(r"@@\s*(?:session\.|global\.|local\.)?(?:innodb_file_format\w*|innodb_large_prefix|innodb_support_xa)\b", re.I),
     "该 InnoDB 变量在 8.0 已移除"),
    ("M8-SQLMODE-NOACU", re.compile(r"\bNO_AUTO_CREATE_USER\b", re.I),
     "sql_mode 的 NO_AUTO_CREATE_USER 在 8.0 已移除，设置会报 1231"),
    ("M8-INNODB-SYS", re.compile(r"\bINNODB_SYS_[A-Z_]+|\bINNODB_(?:LOCKS|LOCK_WAITS)\b", re.I),
     "INNODB_SYS_* / INNODB_LOCKS / INNODB_LOCK_WAITS 在 8.0 已移除（改用 INNODB_TABLES / performance_schema.data_locks）"),
    ("M8-MYSQL-PROC", re.compile(r"\bmysql\s*\.\s*(?:proc|event|plugin)\b", re.I),
     "mysql.proc / mysql.event / mysql.plugin 在 8.0 已移除"),
]


def scan(sql: str) -> list[dict]:
    """返回 [{'level','code','detail','line','col'}]；空列表 = 文本层未发现风险。"""
    if not sql or not sql.strip():
        return []
    den = _denoised(sql)
    out: list[dict] = []

    def add(level, code, detail, pos):
        out.append({"level": level, "code": code, "detail": detail,
                    "line": sql.count("\n", 0, pos) + 1,
                    "col": pos - sql.rfind("\n", 0, pos)})

    # ① 保留字裸用作标识符
    toks = [(m.group(0), m.start()) for m in _TOK.finditer(den) if m.group(0).strip()]
    words = [t for t, _ in toks]
    for i, (t, pos) in enumerate(toks):
        if not (t[0].isalpha() or t[0] in "_$") or t.lower() not in RESERVED_80_NEW:
            continue
        prev = words[i - 1].lower() if i else ""
        nxt = words[i + 1].lower() if i + 1 < len(words) else ""
        nxt2 = words[i + 2].lower() if i + 2 < len(words) else ""
        if _is_syntax_use(t.lower(), prev, nxt, nxt2):
            continue
        add("PARSE_FATAL", "M8-RESERVED-IDENT",
            f"`{t}` 是 8.0 新增保留字，此处当标识符裸用（后随 {nxt or '行尾'}）→ 1064", pos)

    # ② 规则表
    for bucket, name in ((PARSE_FATAL, "PARSE_FATAL"), (RUNTIME_FATAL, "RUNTIME_FATAL")):
        for code, pat, msg in bucket:
            for m in pat.finditer(sql if code == "M8-SQLMODE-NOACU" else den):
                add(name, code, msg, m.start())

    seen, uniq = set(), []
    for it in out:
        k = (it["code"], it["line"], it["col"])
        if k not in seen:
            seen.add(k)
            uniq.append(it)
    return sorted(uniq, key=lambda x: (x["line"], x["col"]))


def check_for_keywords(query: str) -> list[str]:
    """drop-in 替换原函数。返回 ['PARSE_FATAL:M8-XXX', ...]，空列表表示无风险。"""
    return [f"{i['level']}:{i['code']}" for i in scan(query)]


def precheck(rows):
    """对一批采样做文本预检查，按语句去重后返回 (需短路数, 需人工看数, 风险明细)。"""
    cache, out = {}, []
    for sql in rows:
        if not sql or not sql.strip():
            continue
        key = sql.strip()
        if key not in cache:
            cache[key] = scan(key)
        if cache[key]:
            out.append((key, cache[key]))
    return out
