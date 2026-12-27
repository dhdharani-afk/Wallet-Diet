from sqlalchemy import text
from sqlalchemy.engine import Engine


def _get_columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    return {row[1] for row in rows}


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"),
        {"t": table_name},
    ).fetchone()
    return row is not None


def run_safe_migrations(engine: Engine) -> None:
    """
    Safely migrate an existing SQLite database without deleting existing financial records
    and without assigning unowned legacy records to any newly registered user.
    """
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        conn.execute(text("PRAGMA legacy_alter_table=ON"))
        conn.commit()

    with engine.begin() as conn:
        # 1. Migrate users table
        if _table_exists(conn, "users"):
            cols = _get_columns(conn, "users")
            if "name" in cols or "email" not in cols:
                conn.execute(text("ALTER TABLE users RENAME TO _old_users"))
                conn.execute(text("""
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY,
                        full_name VARCHAR(120) NOT NULL DEFAULT 'Dharani',
                        email VARCHAR(255),
                        hashed_password VARCHAR(255),
                        google_id VARCHAR(255),
                        profile_picture VARCHAR(500),
                        auth_provider VARCHAR(20) NOT NULL DEFAULT 'email',
                        avatar VARCHAR(50) NOT NULL DEFAULT 'DT',
                        created_at DATETIME,
                        updated_at DATETIME,
                        last_login DATETIME
                    )
                """))
                name_expr = "COALESCE(full_name, name, 'Dharani')" if "full_name" in cols else "COALESCE(name, 'Dharani')"
                conn.execute(text(f"""
                    INSERT INTO users (id, full_name, avatar, created_at, updated_at)
                    SELECT id, {name_expr}, COALESCE(avatar, 'DT'), created_at, updated_at
                    FROM _old_users
                """))
                conn.execute(text("DROP TABLE _old_users"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_id ON users (google_id)"))

        # 2. Add user_id to simple tables
        for tbl in (
            "transactions",
            "savings_goals",
            "savings_contributions",
            "recurring_transactions",
            "settings",
        ):
            if _table_exists(conn, tbl):
                cols = _get_columns(conn, tbl)
                if "user_id" not in cols:
                    conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE"))
                    conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{tbl}_user_id ON {tbl} (user_id)"))

        # 3. Rebuild monthly_budgets & category_budgets if user_id missing (to update UNIQUE constraint)
        if _table_exists(conn, "monthly_budgets"):
            cols = _get_columns(conn, "monthly_budgets")
            if "user_id" not in cols:
                conn.execute(text("ALTER TABLE monthly_budgets RENAME TO _old_monthly_budgets"))
                conn.execute(text("""
                    CREATE TABLE monthly_budgets (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                        year INTEGER NOT NULL,
                        month INTEGER NOT NULL,
                        monthly_income_paise INTEGER NOT NULL DEFAULT 0,
                        additional_income_paise INTEGER NOT NULL DEFAULT 0,
                        savings_target_paise INTEGER NOT NULL DEFAULT 0,
                        fixed_expenses_paise INTEGER NOT NULL DEFAULT 0,
                        created_at DATETIME,
                        updated_at DATETIME,
                        CONSTRAINT uq_budget_user_ym UNIQUE (user_id, year, month)
                    )
                """))
                conn.execute(text("""
                    INSERT INTO monthly_budgets (id, user_id, year, month, monthly_income_paise, additional_income_paise, savings_target_paise, fixed_expenses_paise, created_at, updated_at)
                    SELECT id, NULL, year, month, monthly_income_paise, additional_income_paise, savings_target_paise, fixed_expenses_paise, created_at, updated_at
                    FROM _old_monthly_budgets
                """))
                conn.execute(text("DROP TABLE _old_monthly_budgets"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_monthly_budgets_user_id ON monthly_budgets (user_id)"))

        if _table_exists(conn, "category_budgets"):
            cols = _get_columns(conn, "category_budgets")
            if "user_id" not in cols:
                conn.execute(text("ALTER TABLE category_budgets RENAME TO _old_category_budgets"))
                conn.execute(text("""
                    CREATE TABLE category_budgets (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                        year INTEGER NOT NULL,
                        month INTEGER NOT NULL,
                        category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
                        limit_paise INTEGER NOT NULL DEFAULT 0,
                        CONSTRAINT uq_cat_budget_uymc UNIQUE (user_id, year, month, category_id)
                    )
                """))
                conn.execute(text("""
                    INSERT INTO category_budgets (id, user_id, year, month, category_id, limit_paise)
                    SELECT id, NULL, year, month, category_id, limit_paise
                    FROM _old_category_budgets
                """))
                conn.execute(text("DROP TABLE _old_category_budgets"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_category_budgets_user_id ON category_budgets (user_id)"))
