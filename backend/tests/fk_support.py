"""让个别用例在 MySQL 上仍能构造悬空引用或拆掉被外键挡住的旧表。"""

from contextlib import contextmanager

from sqlalchemy import text


@contextmanager
def relaxed_foreign_keys(db):
    """写入「引用已不存在」的行时，MySQL 需要暂时放开外键检查。"""
    mysql = db.get_bind().dialect.name == "mysql"
    if mysql:
        db.execute(text("SET FOREIGN_KEY_CHECKS=0"))
    try:
        yield
    finally:
        if mysql:
            db.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def run_ddl(db, *statements: str) -> None:
    """执行建表/删表。MySQL 上先关掉外键，否则删不掉仍被引用的旧表。"""
    bind = db.get_bind()
    if bind.dialect.name != "mysql":
        for statement in statements:
            db.execute(text(statement))
        db.commit()
        return
    autocommit = bind.execution_options(isolation_level="AUTOCOMMIT")
    with autocommit.connect() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for statement in statements:
            connection.execute(text(statement))
        connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    db.expire_all()
