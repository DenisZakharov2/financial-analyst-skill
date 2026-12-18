"""SQL write guard: защита от записывающих SQL-операций в плагинах.

Проверяет SQL-запросы на наличие опасных операторов (INSERT, UPDATE, DELETE,
DROP, ALTER, CREATE, TRUNCATE, MERGE, UPSERT, GRANT, REVOKE, DO, SET и т.п.)
и блокирует их выполнение. Использует строгий allowlist (SELECT, WITH, SHOW,
DESCRIBE, EXPLAIN) и защиту от опасных функций PostgreSQL и SELECT INTO.
"""

from __future__ import annotations

import re

try:
    from sqlparse import parse as _sqlparse_parse
    from sqlparse.sql import Statement
    HAS_SQLPARSE = True
except ImportError:  # pragma: no cover - опциональная зависимость
    HAS_SQLPARSE = False
    _sqlparse_parse = None  # type: ignore[assignment]
    Statement = object  # type: ignore[misc, assignment]


class SqlWriteBlocked(Exception):
    """Возникает, когда SQL-запрос содержит запрещённую write-операцию."""

    def __init__(self, statement: str, reason: str):
        self.statement = statement
        self.reason = reason
        super().__init__(f"SQL write guard blocked: {reason} — {statement[:120]}")


# Операторы, которые модифицируют данные, схему или состояние сессии
FORBIDDEN_KEYWORDS = frozenset({
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "MERGE", "UPSERT", "COPY", "LOAD", "GRANT", "REVOKE",
    "EXECUTE", "EXEC", "CALL", "PRAGMA", "ATTACH", "DETACH",
    "VACUUM", "ANALYZE", "REINDEX", "CLUSTER", "DO", "SET", "RESET",
    "LISTEN", "NOTIFY", "PREPARE", "DEALLOCATE", "LOCK",
})

# Операторы, которые запрещены только как верхнеуровневый statement (чтобы не ломать SELECT REPLACE(...))
TOP_LEVEL_FORBIDDEN = frozenset({"REPLACE"})

# Белый список допустимых начальных операторов (только чтение)
ALLOWED_KEYWORDS = frozenset({
    "SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN", "VALUES",
})

# Опасные функции и конструкции PostgreSQL/SQLite внутри SELECT
_DANGEROUS_CONSTRUCT_RE = re.compile(
    r"\b(pg_read_file|pg_read_binary_file|pg_ls_dir|pg_stat_file|"
    r"lo_export|lo_import|lo_unlink|dblink_exec|dblink_connect|"
    r"pg_terminate_backend|pg_cancel_backend|pg_reload_conf|set_config)\s*\(",
    re.IGNORECASE,
)
_SELECT_INTO_RE = re.compile(r"\bSELECT\b[\s\S]*?\bINTO\b\s+(?:TEMP(?:ORARY)?\s+)?(?:TABLE\s+)?[a-zA-Z_\"]", re.IGNORECASE)
_DOLLAR_QUOTE_RE = re.compile(r"\$[a-zA-Z_0-9]*\$")
_SQL_COMMENT_RE = re.compile(r"--[^\n]*|/\*[\s\S]*?\*/")
_WORD_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")


class SqlWriteGuard:
    """Проверка SQL-запросов на отсутствие write-операций (allowlist + denylist)."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.blocked_statements: list[str] = []

    def _block(self, statement: str, reason: str) -> None:
        self.blocked_statements.append(statement)
        raise SqlWriteBlocked(statement, reason)

    def check(self, sql: str) -> None:
        """Проверить SQL-запрос на write-операции."""
        if not self.enabled or not sql or not sql.strip():
            return

        if HAS_SQLPARSE and _sqlparse_parse is not None:
            for stmt in _sqlparse_parse(sql):
                self._check_statement_sqlparse(stmt)
        else:
            for raw_stmt in sql.split(";"):
                if raw_stmt.strip():
                    self._check_statement_fallback(raw_stmt)

    def _check_common_patterns(self, stmt_text: str) -> None:
        stripped = _SQL_COMMENT_RE.sub(" ", stmt_text).strip()
        if not stripped:
            return
        if _DOLLAR_QUOTE_RE.search(stripped):
            self._block(stmt_text, "Запрещены dollar-quoted блоки ($$...$$)")
        if _DANGEROUS_CONSTRUCT_RE.search(stripped):
            self._block(stmt_text, "Запрещённый вызов системной/записывающей SQL-функции")
        if _SELECT_INTO_RE.search(stripped):
            self._block(stmt_text, "Запрещённая операция SELECT INTO (создание таблицы)")

    def _check_statement_fallback(self, stmt_text: str) -> None:
        self._check_common_patterns(stmt_text)
        cleaned = _SQL_COMMENT_RE.sub(" ", stmt_text).strip()
        if not cleaned:
            return
        words = [w.upper() for w in _WORD_RE.findall(cleaned)]
        if not words:
            return
        first = words[0]
        if first in FORBIDDEN_KEYWORDS or first in TOP_LEVEL_FORBIDDEN:
            self._block(stmt_text, f"Запрещённая операция '{first}' (модификация данных/схемы)")
        if first not in ALLOWED_KEYWORDS:
            self._block(stmt_text, f"Оператор '{first}' не входит в список разрешённых (только чтение)")
        for word in words[1:]:
            if word in FORBIDDEN_KEYWORDS:
                self._block(stmt_text, f"Запрещённая операция '{word}' во вложенном запросе")

    def _check_statement_sqlparse(self, stmt: Statement) -> None:
        stmt_text = str(stmt)
        self._check_common_patterns(stmt_text)

        first_token = stmt.token_first(skip_ws=True, skip_cm=True)
        if first_token is None:
            return

        keyword = first_token.normalized.upper()
        if keyword in FORBIDDEN_KEYWORDS or keyword in TOP_LEVEL_FORBIDDEN:
            self._block(stmt_text, f"Запрещённая операция '{keyword}' (модификация данных/схемы)")
        if keyword not in ALLOWED_KEYWORDS:
            self._block(stmt_text, f"Оператор '{keyword}' не входит в список разрешённых (только чтение)")

        self._check_recursive(stmt)

    def _check_recursive(self, item) -> None:
        if hasattr(item, "tokens"):
            for token in item.tokens:
                if getattr(token, "is_whitespace", False):
                    continue
                ttype = getattr(token, "ttype", None)
                # Пропускаем строковые литералы и комментарии
                if ttype is not None and any(k in str(ttype) for k in ("Literal.String", "Comment")):
                    continue
                if hasattr(token, "normalized") and token.normalized:
                    upper = token.normalized.upper()
                    if upper in FORBIDDEN_KEYWORDS and (ttype is None or "Keyword" in str(ttype)):
                        self._block(
                            str(item),
                            f"Запрещённая операция '{upper}' во вложенном запросе",
                        )
                if hasattr(token, "tokens"):
                    self._check_recursive(token)

    def check_file(self, path: str) -> None:
        """Проверить SQL-файл на write-операции."""
        from pathlib import Path

        sql_text = Path(path).read_text(encoding="utf-8")
        self.check(sql_text)

    def get_blocked(self) -> list[str]:
        """Вернуть список заблокированных statement'ов."""
        return list(self.blocked_statements)


# Глобальный экземпляр для удобства (используется в pipeline)
default_guard = SqlWriteGuard(enabled=True)
