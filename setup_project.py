import os
from pathlib import Path
import mysql.connector
import qrcode
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()


def init_database():
    """Создаёт таблицы и начальные данные из sql/schema.sql от имени root."""
    conn = mysql.connector.connect(
        host=os.environ.get('DB_HOST', '127.0.0.1'),
        port=int(os.environ.get('DB_PORT', 3307)),
        user='root',
        password=os.environ.get('MYSQL_ROOT_PASSWORD', 'root_pass_2026'),
        charset='utf8mb4'
    )
    sql_text = Path('sql/schema.sql').read_text(encoding='utf-8')
    with conn.cursor() as cur:
        for statement in sql_text.split(';'):
            stmt = statement.strip()
            if stmt:
                cur.execute(stmt)
    conn.commit()
    conn.close()
    print('[OK] Таблицы и справочники успешно созданы.')


def seed_demo_data():
    """Добавляет тестовых пользователей для всех ролей и демо-заявки."""
    conn = mysql.connector.connect(
        host=os.environ.get('DB_HOST', '127.0.0.1'),
        port=int(os.environ.get('DB_PORT', 3307)),
        user=os.environ.get('MYSQL_USER', 'repair_app'),
        password=os.environ.get('MYSQL_PASSWORD', 'app_pass_2026'),
        database=os.environ.get('MYSQL_DATABASE', 'repair_db'),
        charset='utf8mb4'
    )
    pwd = generate_password_hash('12345678')
    users = [
        ('client', 'Иванов Иван Иванович', '+7 (999) 111-22-33', 'client1', pwd),
        ('operator', 'Петрова Анна Сергеевна', '+7 (999) 222-33-44', 'operator1', pwd),
        ('master', 'Сидоров Алексей Петрович', '+7 (999) 333-44-55', 'master1', pwd),
        ('master', 'Козлов Дмитрий Олегович', '+7 (999) 444-55-66', 'master2', pwd),
        ('manager', 'Смирнова Елена Викторовна', '+7 (999) 555-66-77', 'manager1', pwd),
    ]
    with conn.cursor() as cur:
        for role_code, full_name, phone, login, password_hash in users:
            cur.execute("SELECT id FROM roles WHERE code=%s", (role_code,))
            role_id = cur.fetchone()[0]
            cur.execute("""
                INSERT IGNORE INTO users (role_id, full_name, phone, login, password_hash)
                VALUES (%s, %s, %s, %s, %s)
            """, (role_id, full_name, phone, login, password_hash))

        cur.execute("SELECT id FROM users WHERE login='client1'")
        client_id = cur.fetchone()[0]
        cur.execute("SELECT id FROM users WHERE login='master1'")
        master_id = cur.fetchone()[0]

        cur.execute("""
            INSERT IGNORE INTO requests
            (request_number, created_at, due_at, model_id, client_id, master_id, status_id, fault_type_id, description, priority, repair_started_at, completed_at, work_report)
            VALUES
            ('REQ-1001', DATE_SUB(NOW(), INTERVAL 5 HOUR), DATE_ADD(NOW(), INTERVAL 2 DAY), 1, %s, %s, 4, 3,
             'Холодильник перестал морозить верхнюю камеру', 'high',
             DATE_SUB(NOW(), INTERVAL 4 HOUR), DATE_SUB(NOW(), INTERVAL 1 HOUR),
             'Заменён датчик температуры и проведена диагностика компрессора.'),
            ('REQ-1002', DATE_SUB(NOW(), INTERVAL 1 DAY), DATE_ADD(NOW(), INTERVAL 1 DAY), 3, %s, %s, 2, 2,
             'Подтекает вода из-под дверцы при отжиме', 'normal',
             DATE_SUB(NOW(), INTERVAL 2 HOUR), NULL, NULL)
        """, (client_id, master_id, client_id, master_id))
    conn.commit()
    conn.close()
    print('[OK] Демо-пользователи (пароль 12345678) и заявки созданы.')


def generate_qr():
    """Генерирует QR-код оценки качества обслуживания для готовых заявок."""
    url = (
        "https://google.com"
        "1FAIpQLSdhZcExx6LSIXxk0ub55mSu-WIh23WYdGG9HY5EZhLDo7P8eA"
        "/viewform?usp=sf_link"
    )
    Path('static').mkdir(exist_ok=True)
    qrcode.make(url).save('static/feedback_qr.png')
    print('[OK] QR-код сохранён в static/feedback_qr.png.')


if __name__ == '__main__':
    init_database()
    seed_demo_data()
    generate_qr()
