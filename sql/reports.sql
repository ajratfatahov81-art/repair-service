USE repair_db;

-- 1. Количество выполненных заявок
SELECT COUNT(*) AS completed_count
FROM requests r
JOIN statuses s ON s.id = r.status_id
WHERE s.code = 'ready';

-- 2. Среднее время выполнения заявки в часах
SELECT ROUND(AVG(TIMESTAMPDIFF(MINUTE, r.created_at, r.completed_at)) / 60.0, 2) AS avg_hours
FROM requests r
JOIN statuses s ON s.id = r.status_id
WHERE s.code = 'ready' AND r.completed_at IS NOT NULL;

-- 3. Статистика по типам неисправностей
SELECT f.name AS fault_type, COUNT(r.id) AS request_count
FROM fault_types f
LEFT JOIN requests r ON r.fault_type_id = f.id
GROUP BY f.id, f.name
ORDER BY request_count DESC;
