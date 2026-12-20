import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()


def get_connection():
    """Возвращает подключение к базе данных MySQL."""
    return mysql.connector.connect(
        host=os.environ.get('DB_HOST', '127.0.0.1'),
        port=int(os.environ.get('DB_PORT', 3307)),
        user=os.environ.get('MYSQL_USER', 'repair_app'),
        password=os.environ.get('MYSQL_PASSWORD', 'app_pass_2026'),
        database=os.environ.get('MYSQL_DATABASE', 'repair_db'),
        charset='utf8mb4'
    )


if __name__ == '__main__':
    with get_connection() as conn:
        print('MySQL connected:', conn.is_connected())
