from __future__ import annotations

import re

import sqlglot
from sqlglot import exp

from app.core.config import settings


class UnsafeSQL(Exception):
    """
    Raised whenever generated SQL violates
    one of our static safety rules.
    """

    pass


BANNED_NODE_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Grant,
    exp.TruncateTable,
    exp.Merge,
)

# PostgreSQL functions that should never appear
# in generated analytics SQL.
DANGEROUS_FUNCTIONS = {
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_stat_file",
    "pg_logdir_ls",
    "pg_rotate_logfile",
    "pg_reload_conf",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "pg_create_physical_replication_slot",
    "pg_drop_replication_slot",
    "pg_start_backup",
    "pg_stop_backup",
    "lo_import",
    "lo_export",
    "dblink_connect",
    "dblink_connect_u",
    "dblink_exec",
}

# SQL commands/keywords that should never be
# produced by an NL→SQL analytics assistant.
DANGEROUS_SQL_PATTERNS = [
    r"\bcopy\b",
    r"\bvacuum\b",
    r"\breindex\b",
    r"\brefresh\s+materialized\s+view\b",
    r"\bset\s+",
    r"\breset\s+",
    r"\bexecute\s+",
    r"\bcall\s+",
    r"\bprepare\s+",
    r"\bdeallocate\s+",
]


def _strip_code_fences(sql: str) -> str:
    """
    Converts:

        ```sql
        SELECT ...
        ```

    into:

        SELECT ...
    """

    sql = sql.strip()

    sql = re.sub(
        r"^```(?:sql|postgresql|postgres)?\s*",
        "",
        sql,
        flags=re.IGNORECASE,
    )

    sql = re.sub(
        r"\s*```$",
        "",
        sql,
        flags=re.IGNORECASE,
    )

    return sql.strip()


def _check_dangerous_patterns(sql: str) -> None:

    normalized = sql.lower()

    for pattern in DANGEROUS_SQL_PATTERNS:
        if re.search(pattern, normalized):
            raise UnsafeSQL(
                f"dangerous SQL construct detected: {pattern}"
            )


def _check_banned_nodes(tree: exp.Expression) -> None:

    for node_type in BANNED_NODE_TYPES:

        node = tree.find(node_type)

        if node is not None:
            raise UnsafeSQL(
                "mutating operation blocked: "
                f"{node_type.__name__}"
            )


def _check_dangerous_functions(
    tree: exp.Expression,
) -> None:

    for function in tree.find_all(exp.Func):

        function_name = (
            function.name or ""
        ).lower()

        if function_name in DANGEROUS_FUNCTIONS:
            raise UnsafeSQL(
                "dangerous PostgreSQL function blocked: "
                f"{function_name}"
            )


def _check_select_only(
    tree: exp.Expression,
) -> None:

    allowed_root_types = (
        exp.Select,
        exp.Union,
        exp.Subquery,
    )

    if not isinstance(
        tree,
        allowed_root_types,
    ):
        raise UnsafeSQL(
            "only SELECT queries are allowed; "
            f"received {type(tree).__name__}"
        )


def _get_cte_names(
    tree: exp.Expression,
) -> set[str]:

    return {
        cte.alias_or_name.lower()
        for cte in tree.find_all(exp.CTE)
        if cte.alias_or_name
    }


def _check_allowed_tables(
    tree: exp.Expression,
    allowed_tables: set[str],
) -> None:

    allowed = {
        table.lower()
        for table in allowed_tables
    }

    cte_names = _get_cte_names(tree)

    for table in tree.find_all(exp.Table):

        name = table.name.lower()

        # A CTE is a virtual table.
        if name in cte_names:
            continue

        if name not in allowed:
            raise UnsafeSQL(
                f"table not permitted: {table.name}"
            )


def _check_join_count(
    tree: exp.Expression,
) -> None:

    joins = list(
        tree.find_all(exp.Join)
    )

    if len(joins) > settings.max_joins:
        raise UnsafeSQL(
            f"join count exceeds limit: "
            f"{len(joins)} > {settings.max_joins}"
        )


def _check_select_into(
    tree: exp.Expression,
) -> None:

    # PostgreSQL SELECT INTO creates a table.
    #
    # sqlglot represents this using the "into"
    # argument on SELECT.
    for select in tree.find_all(exp.Select):

        if select.args.get("into") is not None:
            raise UnsafeSQL(
                "SELECT INTO is not allowed"
            )


def _inject_limit(
    tree: exp.Expression,
) -> exp.Expression:

    max_rows = settings.max_rows

    # For normal SELECT, add LIMIT.
    if isinstance(tree, exp.Select):

        if tree.args.get("limit") is None:
            return tree.limit(max_rows)

    return tree


def validate(
    sql: str,
    allowed_tables: set[str],
) -> str:

    if not sql or not sql.strip():
        raise UnsafeSQL(
            "empty SQL"
        )

    sql = _strip_code_fences(sql)

    if not sql:
        raise UnsafeSQL(
            "empty SQL after parsing"
        )

    _check_dangerous_patterns(sql)

    try:
        statements = sqlglot.parse(
            sql,
            read="postgres",
        )
    except sqlglot.ParseError as exc:
        raise UnsafeSQL(
            f"unparseable SQL: {exc}"
        ) from exc

    # The query must contain exactly one statement.
    if len(statements) != 1:
        raise UnsafeSQL(
            "exactly one SQL statement is required"
        )

    tree = statements[0]

    if tree is None:
        raise UnsafeSQL(
            "empty SQL statement"
        )

    _check_select_only(tree)

    _check_banned_nodes(tree)

    _check_select_into(tree)

    _check_dangerous_functions(tree)

    _check_allowed_tables(
        tree,
        allowed_tables,
    )

    _check_join_count(tree)

    tree = _inject_limit(tree)

    return tree.sql(
        dialect="postgres",
        pretty=True,
    )