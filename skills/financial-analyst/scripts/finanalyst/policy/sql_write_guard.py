"""SQL write guard: защита от записывающих SQL-операций в плагинах.

Проверяет SQL-запросы на наличие dangereux операторов (INSERT, UPDATE, DELETE,
DROP, ALTER, CREATE, TRUNCATE, MERGE, UPSERT, GRANT, REVOKE и т.п.) и блокирует
их выполнение. Разрешаются только SELECT и безопасные чтения.

Использование:
    from finanalyst.policy.sql_write_guard import SqlWriteGuard, SqlWriteBlocked

    guard = SqlWriteGuard()
    guard.check("SELECT * FROM portfolio")  # OK
    guard.check("DELETE FROM portfolio")    # raise SqlWriteBlocked
"""

from __future__ import annotations

from sqlparse import parse
from sqlparse.sql import Statement


class SqlWriteBlocked(Exception):
    """Возникает, когда SQL-запрос содержит запрещённую write-операцию."""

    def __init__(self, statement: str, reason: str):
        self.statement = statement
        self.reason = reason
        super().__init__(f"SQL write guard blocked: {reason} — {statement[:120]}")


# Операторы, которые модифицируют данные или схему (запрещены в плагинах)
FORBIDDEN_KEYWORDS = frozenset({
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "MERGE", "UPSERT", "REPLACE", "COPY", "LOAD", "GRANT", "REVOKE",
    "EXECUTE", "EXEC", "CALL", "PRAGMA", "ATTACH", "DETACH",
    "VACUUM", "ANALYZE", "REINDEX", "CLUSTER",
})

# Операторы, которые безопасны (только чтение)
ALLOWED_KEYWORDS = frozenset({
    "SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN", "PREPARE",
})


class SqlWriteGuard:
    """Проверка SQL-запросов на отсутствие write-операций."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.blocked_statements: list[str] = []

    def check(self, sql: str) -> None:
        """Проверить SQL-запрос на write-операции.

        Raises:
            SqlWriteBlocked: Если обнаружен запрещённый оператор.
        """
        if not self.enabled:
            return

        if not sql or not sql.strip():
            return

        # Разбиваем на отдельные statement'ы
        statements = parse(sql)

        for stmt in statements:
            self._check_statement(stmt)

    def _check_statement(self, stmt: Statement) -> None:
        """Проверить один statement."""
        # Получаем первый токен — ключевое слово операции
        first_token = stmt.token_first(skip_ws=True)
        if first_token is None:
            return

        keyword = first_token.normalized.upper()

        # Проверяем на запрещённые ключевые слова
        if keyword in FORBIDDEN_KEYWORDS:
            self.blocked_statements.append(str(stmt))
            raise SqlWriteBlocked(
                str(stmt),
                f"Запрещённая операция '{keyword}' (модификация данных/схемы)",
            )

        # Проверяем вложенные подзапросы и CTE на запрещённые операции
        self._check_recursive(stmt)

    def _check_recursive(self, item) -> None:
        """Рекурсивно проверить вложенные элементы на write-операции."""
        if hasattr(item, "tokens"):
            for token in item.tokens:
                if hasattr(token, "normalized") and token.normalized:
                    upper = token.normalized.upper()
                    if upper in FORBIDDEN_KEYWORDS:
                        self.blocked_statements.append(str(item))
                        raise SqlWriteBlocked(
                            str(item),
                            f"Запрещённая операция '{upper}' в вложенном запросе",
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
