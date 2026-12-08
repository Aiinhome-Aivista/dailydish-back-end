import mysql.connector
from mysql.connector import pooling
import os
from dotenv import load_dotenv

# .env file load kora
load_dotenv()

_db_pool = None


def _get_pool():
    global _db_pool
    if _db_pool is None:
        _db_pool = pooling.MySQLConnectionPool(
            pool_name="dailydish_pool",
            pool_size=int(os.getenv("DB_POOL_SIZE", 10)),
            pool_reset_session=True,
            host=os.getenv("DB_HOST"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),
            port=int(os.getenv("DB_PORT", 3306)),
            charset=os.getenv("DB_DEFAULT_CHARSET", "utf8mb4"),
        )
    return _db_pool


def get_db_connection():
    """
    Connection pool theke MySQL connection ney (fallback: direct connection).
    conn.close() call korle connection pool-e return hoye jay.
    """
    try:
        return _get_pool().get_connection()
    except mysql.connector.Error as pool_err:
        try:
            return mysql.connector.connect(
                host=os.getenv("DB_HOST"),
                user=os.getenv("DB_USER"),
                password=os.getenv("DB_PASSWORD"),
                database=os.getenv("DB_NAME"),
                port=int(os.getenv("DB_PORT", 3306)),
                charset=os.getenv("DB_DEFAULT_CHARSET", "utf8mb4"),
            )
        except mysql.connector.Error as err:
            print(f"Error: {err} (pool: {pool_err})")
            return None
