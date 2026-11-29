from sqlalchemy import text

from initialize_database import create_database_engine


def main():
    """Connect to PostgreSQL and print the current database name."""

    engine = create_database_engine()

    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT current_database()")
        )

        database_name = result.scalar_one()

    print("Database connection successful!")
    print(f"Connected database: {database_name}")


if __name__ == "__main__":
    main()