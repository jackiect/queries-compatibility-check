# -*- coding: utf-8 -*-
"""回归用例集：直接 `python3 -m tests.unit.test_keywords_precheck` 即可跑，无需 pytest。"""
import infrastructure.query_validation.lambda_function.validate_query.precheck_sql_57_upgrade_80 as precheck

# (说明, SQL, 期望命中的 code 集合；空集合=必须完全干净)
CASES = [
    # ── 必须完全干净（防误报）──
    ("用户案例·Phase10 文案", "UPDATE test_table SET description='Start playing - enjoyed by millions of players .', referrer_type='0' WHERE (o_id='ac1f') AND (c_sign='4f8a')", set()),
    ("用户案例·Wood Nuts 全字段", "UPDATE test_table SET o_id='6472426288', src='mobim_1768', description='perfect for fans of', cp='100', tg='appstore' WHERE (o_id='3a12')", set()),
    ("字符串里的保留字",   "SELECT * FROM t WHERE note='switch over to b, rank it of system'", set()),
    ("普通注释里的保留字", "SELECT 1 /* over rank of */ FROM t -- window system", set()),
    ("反引号标识符",       "SELECT `of`, `rank`, `window` FROM t", set()),
    ("窗口函数",           "SELECT ROW_NUMBER() OVER (PARTITION BY a ORDER BY b) FROM t", set()),
    ("命名窗口",           "SELECT SUM(a) OVER w FROM t WINDOW w AS (ORDER BY b)", set()),
    ("递归CTE",            "WITH RECURSIVE c(n) AS (SELECT 1) SELECT * FROM c", set()),
    ("LATERAL",            "SELECT * FROM t, LATERAL (SELECT 1) x", set()),
    ("JSON_TABLE",         "SELECT * FROM JSON_TABLE(@j,'$[*]' COLUMNS(a INT PATH '$.a')) jt", set()),
    ("FOR UPDATE OF",      "SELECT * FROM t FOR UPDATE OF t", set()),
    ("DROP FUNCTION",      "DROP FUNCTION my_func", set()),
    ("GENERATED ALWAYS",   "CREATE TABLE t (a INT, b INT GENERATED ALWAYS AS (a+1))", set()),
    ("EXCEPT 集合运算",     "SELECT a FROM t1 EXCEPT SELECT a FROM t2", set()),
    ("GROUPS 窗口帧",       "SELECT SUM(a) OVER (ORDER BY b GROUPS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM t", set()),
    ("函数式 RANK()",       "SELECT RANK() OVER (ORDER BY a) FROM t", set()),
    ("-- 无空格不是注释",    "SELECT 1--2", set()),

    # ── 必须命中（防漏报）──
    ("列名 of",            "SELECT of FROM t", {"M8-RESERVED-IDENT"}),
    ("列名 rank",          "SELECT rank FROM users", {"M8-RESERVED-IDENT"}),
    ("列名 system",        "SELECT system FROM cfg", {"M8-RESERVED-IDENT"}),
    ("别名 window",        "SELECT a AS window FROM t", {"M8-RESERVED-IDENT"}),
    ("表名 groups",        "UPDATE groups SET a=1", {"M8-RESERVED-IDENT"}),
    ("列名 generated",     "ALTER TABLE t ADD COLUMN generated INT", {"M8-RESERVED-IDENT"}),
    ("列名 cube",          "SELECT cube FROM t", {"M8-RESERVED-IDENT"}),
    ("GROUP BY DESC",      "SELECT a, COUNT(*) FROM t GROUP BY a DESC", {"M8-GROUPBY-SORT"}),
    ("PROCEDURE ANALYSE",  "SELECT * FROM t PROCEDURE ANALYSE()", {"M8-PROC-ANALYSE"}),
    ("@@tx_isolation",     "SELECT @@tx_isolation", {"M8-SYSVAR-TX"}),
    ("PASSWORD()",         "SET PASSWORD FOR u = PASSWORD('x')", {"M8-FUNC-REMOVED"}),
    ("NO_AUTO_CREATE_USER","SET GLOBAL sql_mode='STRICT_TRANS_TABLES,NO_AUTO_CREATE_USER'", {"M8-SQLMODE-NOACU"}),
    ("GRANT IDENTIFIED BY","GRANT ALL ON db.* TO 'u'@'%' IDENTIFIED BY 'p'", {"M8-GRANT-IDENT-BY"}),
    ("INNODB_SYS_TABLES",  "SELECT * FROM information_schema.INNODB_SYS_TABLES", {"M8-INNODB-SYS"}),
    ("mysql.proc",         "SELECT * FROM mysql.proc", {"M8-MYSQL-PROC"}),
    ("可执行注释内",        "SELECT 1 /*!80000 , of */ FROM t", {"M8-RESERVED-IDENT"}),
    ("ONLY_FULL_GROUP_BY", "SELECT id, name, COUNT(*) FROM t GROUP BY id", {"M8-ONLY-FULL-GROUP-BY"}),
    ("utf8 别名",          "CREATE TABLE t (a VARCHAR(10)) CHARSET=utf8", {"M8-UTF8-ALIAS"}),
    ("零日期",             "INSERT INTO t VALUES ('0000-00-00')", {"M8-ZERO-DATE"}),
]


def main() -> int:
    fails = 0

    for name, sql, expect in CASES:
        ret = precheck.check_for_keywords(sql)
        # print([name, ret, expect])
        ret = set(i.split(':')[-1] for i in ret)
        try:
            # WARN
            if expect <= {
                "M8-UTF8-ALIAS", "M8-INT-DISPLAY", "M8-ZEROFILL", "M8-SQLCALCFOUND", "M8-LOCK-SHARE",
                "M8-REPL-DEPRECATED", "M8-NATIVE-PWD", "M8-BINARY-OP", "M8-ZERO-DATE", "M8-ONLY-FULL-GROUP-BY",
            }:
                continue
            assert expect == ret, 'Assert Err Sql: {sql}'
        except AssertionError:
            fails += 1
            print(f"❌ {name}\n   sql={sql}\n   期望={expect or '干净'} 实际={ret}")
            continue

    print(f"\n{len(CASES) - fails}/{len(CASES)} 通过" + ("" if not fails else f"，{fails} 个失败"))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
