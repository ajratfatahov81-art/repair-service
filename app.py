import os
from datetime import datetime
from flask import (
    Flask, request, session, redirect, render_template, flash, abort, url_for
)
from werkzeug.security import check_password_hash, generate_password_hash
import mysql.connector
from db import get_connection

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev_secret_key_change_me')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'


def current_user():
    if 'user_id' not in session:
        return None
    return {
        'id': session['user_id'],
        'role': session['role'],
        'full_name': session.get('full_name', '')
    }


def require_login():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return None


def require_role(*roles):
    if session.get('role') not in roles:
        abort(403)


def can_access_request(cur, req_row, user_id, role):
    """Проверяет право пользователя на просмотр карточки заявки."""
    if role in ('operator', 'manager'):
        return True
    if role == 'client' and req_row['client_id'] == user_id:
        return True
    if role == 'master':
        if req_row['master_id'] == user_id:
            return True
        cur.execute(
            "SELECT 1 FROM request_assistants WHERE request_id=%s AND master_id=%s",
            (req_row['id'], user_id)
        )
        return cur.fetchone() is not None
    return False


@app.context_processor
def inject_globals():
    unread_count = 0
    if 'user_id' in session:
        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT COUNT(*) FROM notifications WHERE recipient_id=%s AND is_read=FALSE",
                        (session['user_id'],)
                    )
                    unread_count = cur.fetchone()[0]
        except Exception:
            unread_count = 0
    return {'user': current_user(), 'unread_count': unread_count, 'now': datetime.now()}


@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('requests_list'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        login_val = request.form.get('login', '').strip()
        password_val = request.form.get('password', '')
        try:
            with get_connection() as conn:
                with conn.cursor(dictionary=True) as cur:
                    cur.execute("""
                        SELECT u.id, u.full_name, u.password_hash, r.code
                        FROM users u
                        JOIN roles r ON r.id = u.role_id
                        WHERE u.login = %s
                    """, (login_val,))
                    user = cur.fetchone()
            if user and check_password_hash(user['password_hash'], password_val):
                session.clear()
                session['user_id'] = user['id']
                session['role'] = user['code']
                session['full_name'] = user['full_name']
                return redirect(url_for('requests_list'))
            flash('Неверный логин или пароль', 'error')
        except mysql.connector.Error:
            flash('Ошибка подключения к базе данных. Проверьте, запущен ли Docker.', 'error')
    return render_template('login.html')


@app.post('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.get('/requests')
def requests_list():
    redir = require_login()
    if redir:
        return redir
    require_role('client', 'operator', 'master', 'manager')

    q = request.args.get('q', '').strip()
    status_filter = request.args.get('status', '').strip()
    only_overdue = request.args.get('overdue', '') == '1'

    sql = """
        SELECT r.id, r.request_number, r.created_at, r.due_at, r.priority,
               et.name AS equipment_type, m.name AS model,
               s.code AS status_code, s.name AS status_name,
               c.full_name AS client_name, u_m.full_name AS master_name
        FROM requests r
        JOIN equipment_models m ON m.id = r.model_id
        JOIN equipment_types et ON et.id = m.type_id
        JOIN statuses s ON s.id = r.status_id
        JOIN users c ON c.id = r.client_id
        LEFT JOIN users u_m ON u_m.id = r.master_id
        WHERE (r.request_number LIKE %s OR m.name LIKE %s OR c.full_name LIKE %s)
    """
    like_q = f'%{q}%'
    params = [like_q, like_q, like_q]

    if status_filter:
        sql += " AND s.code = %s"
        params.append(status_filter)

    if only_overdue:
        sql += " AND r.due_at IS NOT NULL AND r.due_at < NOW() AND s.code != 'ready'"

    role = session['role']
    uid = session['user_id']
    if role == 'client':
        sql += " AND r.client_id = %s"
        params.append(uid)
    elif role == 'master':
        sql += """ AND (r.master_id = %s OR EXISTS (
            SELECT 1 FROM request_assistants a WHERE a.request_id = r.id AND a.master_id = %s
        ))"""
        params.extend([uid, uid])

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute(sql + " ORDER BY r.created_at DESC", params)
            rows = cur.fetchall()
            cur.execute("SELECT code, name FROM statuses ORDER BY id")
            statuses = cur.fetchall()

    return render_template(
        'requests.html',
        rows=rows, q=q, status_filter=status_filter,
        only_overdue=only_overdue, statuses=statuses
    )


@app.route('/requests/new', methods=['GET', 'POST'])
def request_new():
    redir = require_login()
    if redir:
        return redir
    require_role('client', 'operator')

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute("""
                SELECT m.id, CONCAT(et.name, ' — ', m.name) AS title
                FROM equipment_models m
                JOIN equipment_types et ON et.id = m.type_id
                ORDER BY et.name, m.name
            """)
            models = cur.fetchall()
            cur.execute("SELECT id, name FROM fault_types ORDER BY id")
            fault_types = cur.fetchall()
            cur.execute("""
                SELECT u.id, u.full_name, u.phone
                FROM users u JOIN roles r ON r.id = u.role_id
                WHERE r.code = 'client' ORDER BY u.full_name
            """)
            clients = cur.fetchall()

        if request.method == 'POST':
            req_number = request.form.get('request_number', '').strip()
            model_id = request.form.get('model_id')
            fault_type_id = request.form.get('fault_type_id')
            description = request.form.get('description', '').strip()
            priority = request.form.get('priority', 'normal')
            due_at_raw = request.form.get('due_at', '').strip()

            if not req_number or not description:
                flash('Заполните номер заявки и описание проблемы.', 'error')
                return render_template('request_new.html', models=models, fault_types=fault_types, clients=clients)

            if session['role'] == 'client':
                client_id = session['user_id']
                due_at = None
            else:
                client_id = request.form.get('client_id')
                new_client_name = request.form.get('new_client_name', '').strip()
                new_client_phone = request.form.get('new_client_phone', '').strip()
                due_at = due_at_raw.replace('T', ' ') if due_at_raw else None

                if new_client_name:
                    if not any(ch.isdigit() for ch in new_client_phone):
                        flash('Укажите корректный телефон нового клиента.', 'error')
                        return render_template('request_new.html', models=models, fault_types=fault_types, clients=clients)
                    with conn.cursor() as cur:
                        cur.execute("SELECT id FROM roles WHERE code='client'")
                        client_role_id = cur.fetchone()[0]
                        temp_login = f"client_{int(datetime.now().timestamp())}"
                        cur.execute("""
                            INSERT INTO users (role_id, full_name, phone, login, password_hash)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (client_role_id, new_client_name, new_client_phone, temp_login, generate_password_hash('12345678')))
                        client_id = cur.lastrowid

            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM statuses WHERE code='new'")
                    new_status_id = cur.fetchone()[0]
                    cur.execute("""
                        INSERT INTO requests
                        (request_number, due_at, model_id, client_id, status_id, fault_type_id, description, priority)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """, (req_number, due_at, model_id, client_id, new_status_id, fault_type_id, description, priority))
                conn.commit()
                flash(f'Заявка {req_number} успешно создана.', 'success')
                return redirect(url_for('requests_list'))
            except mysql.connector.IntegrityError:
                conn.rollback()
                flash('Заявка с таким номером уже существует или выбраны неверные данные.', 'error')

    suggested_num = f"REQ-{int(datetime.now().timestamp()) % 100000}"
    return render_template(
        'request_new.html', models=models, fault_types=fault_types,
        clients=clients, suggested_num=suggested_num
    )


@app.get('/requests/<int:req_id>')
def request_detail(req_id):
    redir = require_login()
    if redir:
        return redir

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute(
                "SELECT r.*, et.name AS equipment_type, m.name AS model_name, "
                "s.code AS status_code, s.name AS status_name, "
                "ft.name AS fault_type_name, "
                "c.full_name AS client_name, c.phone AS client_phone, "
                "um.full_name AS master_name "
                "FROM requests r "
                "JOIN equipment_models m ON m.id = r.model_id "
                "JOIN equipment_types et ON et.id = m.type_id "
                "JOIN statuses s ON s.id = r.status_id "
                "JOIN fault_types ft ON ft.id = r.fault_type_id "
                "JOIN users c ON c.id = r.client_id "
                "LEFT JOIN users um ON um.id = r.master_id "
                "WHERE r.id = %s",
                (req_id,)
            )
            req_row = cur.fetchone()
            if not req_row:
                abort(404)
            if not can_access_request(cur, req_row, session['user_id'], session['role']):
                abort(403)

            cur.execute(
                "SELECT cm.body, cm.created_at, u.full_name, r.name AS role_name "
                "FROM comments cm "
                "JOIN users u ON u.id = cm.author_id "
                "JOIN roles r ON r.id = u.role_id "
                "WHERE cm.request_id = %s "
                "ORDER BY cm.created_at ASC",
                (req_id,)
            )
            comments = cur.fetchall()

            cur.execute(
                "SELECT name, quantity, ordered_at "
                "FROM request_parts WHERE request_id = %s ORDER BY ordered_at ASC",
                (req_id,)
            )
            parts = cur.fetchall()

            cur.execute(
                "SELECT u.id, u.full_name "
                "FROM request_assistants ra JOIN users u ON u.id = ra.master_id "
                "WHERE ra.request_id = %s",
                (req_id,)
            )
            assistants = cur.fetchall()

            cur.execute(
                "SELECT u.id, u.full_name "
                "FROM users u JOIN roles r ON r.id = u.role_id "
                "WHERE r.code = 'master'"
            )
            all_masters = cur.fetchall()

            cur.execute(
                "SELECT dc.*, u.full_name AS manager_name "
                "FROM deadline_changes dc JOIN users u ON u.id = dc.manager_id "
                "WHERE dc.request_id = %s ORDER BY dc.changed_at DESC",
                (req_id,)
            )
            deadline_history = cur.fetchall()

    return render_template(
        'request_detail.html',
        req=req_row, comments=comments, parts=parts,
        assistants=assistants, all_masters=all_masters,
        deadline_history=deadline_history
    )


@app.route('/requests/<int:req_id>/edit', methods=['GET', 'POST'])
def request_edit(req_id):
    redir = require_login()
    if redir:
        return redir
    require_role('client', 'operator', 'master')

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute(
                "SELECT r.*, s.code AS status_code "
                "FROM requests r JOIN statuses s ON s.id = r.status_id "
                "WHERE r.id = %s",
                (req_id,)
            )
            req_row = cur.fetchone()
            if not req_row:
                abort(404)
            if not can_access_request(cur, req_row, session['user_id'], session['role']):
                abort(403)
            if req_row['status_code'] == 'ready':
                flash('Завершённая заявка доступна только для просмотра.', 'error')
                return redirect(url_for('request_detail', req_id=req_id))

            cur.execute("SELECT id, code, name FROM statuses ORDER BY id")
            statuses = cur.fetchall()
            cur.execute(
                "SELECT u.id, u.full_name "
                "FROM users u JOIN roles r ON r.id = u.role_id "
                "WHERE r.code = 'master' ORDER BY u.full_name"
            )
            masters = cur.fetchall()

        if request.method == 'POST':
            role = session['role']
            try:
                with conn.cursor() as cur:
                    if role == 'client':
                        desc = request.form.get('description', '').strip()
                        if not desc:
                            flash('Описание не может быть пустым.', 'error')
                            return redirect(url_for('request_edit', req_id=req_id))
                        cur.execute("UPDATE requests SET description=%s WHERE id=%s", (desc, req_id))

                    elif role == 'operator':
                        desc = request.form.get('description', '').strip()
                        priority = request.form.get('priority', req_row['priority'])
                        master_id_raw = request.form.get('master_id', '').strip()
                        master_id = int(master_id_raw) if master_id_raw else None
                        if master_id:
                            cur.execute(
                                "SELECT 1 FROM users u JOIN roles r ON r.id = u.role_id "
                                "WHERE u.id=%s AND r.code='master'",
                                (master_id,)
                            )
                            if not cur.fetchone():
                                abort(400)
                        cur.execute(
                            "UPDATE requests SET description=%s, priority=%s, master_id=%s WHERE id=%s",
                            (desc, priority, master_id, req_id)
                        )
                        if master_id and master_id != req_row['master_id']:
                            cur.execute(
                                "INSERT INTO notifications (request_id, recipient_id, message) "
                                "VALUES (%s, %s, %s)",
                                (req_id, master_id, f"Вам назначена заявка {req_row['request_number']}")
                            )

                    elif role == 'master':
                        if req_row['master_id'] != session['user_id']:
                            abort(403)
                        new_code = request.form.get('status_code')
                        work_report = request.form.get('work_report', '').strip()
                        cur.execute("SELECT id FROM statuses WHERE code=%s", (new_code,))
                        st_row = cur.fetchone()
                        if not st_row:
                            abort(400)
                        new_status_id = st_row[0]

                        if new_code == 'in_progress' and req_row['repair_started_at'] is None:
                            cur.execute(
                                "UPDATE requests SET status_id=%s, repair_started_at=NOW() WHERE id=%s",
                                (new_status_id, req_id)
                            )
                        elif new_code == 'ready':
                            cur.execute(
                                "UPDATE requests SET status_id=%s, completed_at=NOW(), work_report=%s WHERE id=%s",
                                (new_status_id, work_report or 'Работы выполнены', req_id)
                            )
                        else:
                            cur.execute("UPDATE requests SET status_id=%s WHERE id=%s", (new_status_id, req_id))

                        if new_code != req_row['status_code']:
                            cur.execute(
                                "INSERT INTO notifications (request_id, recipient_id, message) "
                                "VALUES (%s, %s, %s)",
                                (req_id, req_row['client_id'], f"Статус заявки {req_row['request_number']} изменён на «{new_code}»")
                            )
                            if new_code == 'ready':
                                cur.execute(
                                    "INSERT INTO notifications (request_id, recipient_id, message) "
                                    "SELECT %s, u.id, %s FROM users u JOIN roles r ON r.id=u.role_id "
                                    "WHERE r.code IN ('operator', 'manager')",
                                    (req_id, f"Заявка {req_row['request_number']} готова к выдаче")
                                )

                conn.commit()
                flash('Изменения сохранены.', 'success')
                return redirect(url_for('request_detail', req_id=req_id))
            except Exception:
                conn.rollback()
                flash('Не удалось сохранить изменения.', 'error')

    return render_template('request_edit.html', req=req_row, statuses=statuses, masters=masters)


@app.post('/requests/<int:req_id>/comments')
def add_comment(req_id):
    redir = require_login()
    if redir:
        return redir
    require_role('master')
    body = request.form.get('body', '').strip()
    need_help = request.form.get('need_help') == '1'
    if not body:
        flash('Введите текст комментария.', 'error')
        return redirect(url_for('request_detail', req_id=req_id))

    if need_help:
        body = f"[ТРЕБУЕТСЯ ПОМОЩЬ] {body}"

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM requests WHERE id=%s", (req_id,))
            req_row = cur.fetchone()
            if not req_row or not can_access_request(cur, req_row, session['user_id'], 'master'):
                abort(403)
            cur.execute(
                "INSERT INTO comments (request_id, author_id, body) VALUES (%s, %s, %s)",
                (req_id, session['user_id'], body)
            )
            if need_help:
                cur.execute(
                    "INSERT INTO notifications (request_id, recipient_id, message) "
                    "SELECT %s, u.id, %s FROM users u JOIN roles r ON r.id=u.role_id WHERE r.code='manager'",
                    (req_id, f"Мастер запросил помощь по заявке {req_row['request_number']}")
                )
            conn.commit()
    flash('Комментарий добавлен.', 'success')
    return redirect(url_for('request_detail', req_id=req_id))


@app.post('/requests/<int:req_id>/parts')
def add_part(req_id):
    redir = require_login()
    if redir:
        return redir
    require_role('master')
    part_name = request.form.get('name', '').strip()
    qty_raw = request.form.get('quantity', '0')
    try:
        qty = int(qty_raw)
    except ValueError:
        qty = 0

    if not part_name or qty <= 0:
        flash('Укажите название запчасти и количество больше 0.', 'error')
        return redirect(url_for('request_detail', req_id=req_id))

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM requests WHERE id=%s", (req_id,))
            req_row = cur.fetchone()
            if not req_row or not can_access_request(cur, req_row, session['user_id'], 'master'):
                abort(403)
            cur.execute(
                "INSERT INTO request_parts (request_id, name, quantity) VALUES (%s, %s, %s)",
                (req_id, part_name, qty)
            )
        conn.commit()
    flash('Запчасть добавлена в заказ.', 'success')
    return redirect(url_for('request_detail', req_id=req_id))


@app.post('/requests/<int:req_id>/assist')
def add_assistant(req_id):
    redir = require_login()
    if redir:
        return redir
    require_role('manager')
    assist_master_id = int(request.form.get('master_id', 0))

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute(
                "SELECT r.*, s.code AS status_code FROM requests r "
                "JOIN statuses s ON s.id=r.status_id WHERE r.id=%s",
                (req_id,)
            )
            req_row = cur.fetchone()
            if not req_row or req_row['status_code'] == 'ready' or req_row['master_id'] == assist_master_id:
                flash('Нельзя привлечь выбранного мастера к этой заявке.', 'error')
                return redirect(url_for('request_detail', req_id=req_id))
            try:
                cur.execute(
                    "INSERT INTO request_assistants (request_id, master_id, assigned_by) VALUES (%s, %s, %s)",
                    (req_id, assist_master_id, session['user_id'])
                )
                cur.execute(
                    "INSERT INTO notifications (request_id, recipient_id, message) VALUES (%s, %s, %s)",
                    (req_id, assist_master_id, f"Вы привлечены как доп. мастер к заявке {req_row['request_number']}")
                )
                conn.commit()
                flash('Дополнительный мастер назначен.', 'success')
            except mysql.connector.IntegrityError:
                conn.rollback()
                flash('Этот мастер уже привлечён к заявке.', 'error')
    return redirect(url_for('request_detail', req_id=req_id))


@app.post('/requests/<int:req_id>/extend')
def extend_deadline(req_id):
    redir = require_login()
    if redir:
        return redir
    require_role('manager')
    new_due_raw = request.form.get('new_due_at', '').strip()
    agreement_note = request.form.get('agreement_note', '').strip()
    agreed = request.form.get('client_agreed') == '1'

    if not agreed or not new_due_raw or not agreement_note:
        flash('Для продления срока нужно согласие клиента, новая дата и комментарий.', 'error')
        return redirect(url_for('request_detail', req_id=req_id))

    new_due_dt = datetime.strptime(new_due_raw.replace('T', ' '), '%Y-%m-%d %H:%M')

    with get_connection() as conn:
        try:
            with conn.cursor(dictionary=True) as cur:
                cur.execute("SELECT * FROM requests WHERE id=%s FOR UPDATE", (req_id,))
                req_row = cur.fetchone()
                old_due = req_row['due_at'] or req_row['created_at']
                if new_due_dt <= old_due:
                    flash('Новая дата должна быть позже текущего срока.', 'error')
                    conn.rollback()
                    return redirect(url_for('request_detail', req_id=req_id))

                cur.execute(
                    "INSERT INTO deadline_changes (request_id, manager_id, old_due_at, new_due_at, agreement_note) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (req_id, session['user_id'], old_due, new_due_dt, agreement_note)
                )
                cur.execute("UPDATE requests SET due_at=%s WHERE id=%s", (new_due_dt, req_id))
                cur.execute(
                    "INSERT INTO notifications (request_id, recipient_id, message) VALUES (%s, %s, %s)",
                    (req_id, req_row['client_id'], f"Срок по заявке {req_row['request_number']} продлён до {new_due_dt}")
                )
            conn.commit()
            flash('Срок выполнения заявки успешно продлён.', 'success')
        except Exception:
            conn.rollback()
            flash('Ошибка при продлении срока.', 'error')
    return redirect(url_for('request_detail', req_id=req_id))


@app.get('/notifications')
def notifications_list():
    redir = require_login()
    if redir:
        return redir
    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute(
                "SELECT n.*, r.request_number "
                "FROM notifications n JOIN requests r ON r.id = n.request_id "
                "WHERE n.recipient_id = %s "
                "ORDER BY n.is_read ASC, n.created_at DESC",
                (session['user_id'],)
            )
            items = cur.fetchall()
    return render_template('notifications.html', items=items)


@app.post('/notifications/<int:notif_id>/read')
def notification_read(notif_id):
    redir = require_login()
    if redir:
        return redir
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE notifications SET is_read=TRUE WHERE id=%s AND recipient_id=%s",
                (notif_id, session['user_id'])
            )
        conn.commit()
    return redirect(url_for('notifications_list'))


@app.get('/reports')
def reports():
    redir = require_login()
    if redir:
        return redir
    require_role('operator', 'manager')

    with get_connection() as conn:
        with conn.cursor(dictionary=True) as cur:
            cur.execute(
                "SELECT COUNT(*) AS completed_count "
                "FROM requests r JOIN statuses s ON s.id=r.status_id "
                "WHERE s.code='ready'"
            )
            completed_count = cur.fetchone()['completed_count']

            cur.execute(
                "SELECT ROUND(AVG(TIMESTAMPDIFF(MINUTE, r.created_at, r.completed_at))/60.0, 2) AS avg_hours "
                "FROM requests r JOIN statuses s ON s.id=r.status_id "
                "WHERE s.code='ready' AND r.completed_at IS NOT NULL"
            )
            avg_hours = cur.fetchone()['avg_hours']

            cur.execute(
                "SELECT f.name AS fault_type, COUNT(r.id) AS request_count "
                "FROM fault_types f LEFT JOIN requests r ON r.fault_type_id=f.id "
                "GROUP BY f.id, f.name ORDER BY request_count DESC"
            )
            by_fault = cur.fetchall()

    return render_template(
        'reports.html',
        completed_count=completed_count,
        avg_hours=avg_hours,
        by_fault=by_fault
    )


if __name__ == '__main__':
    app.run(debug=True)

