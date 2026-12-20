CREATE DATABASE IF NOT EXISTS repair_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE repair_db;

CREATE TABLE roles (
  id INT AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(30) NOT NULL UNIQUE,
  name VARCHAR(100) NOT NULL
);

CREATE TABLE users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  role_id INT NOT NULL,
  full_name VARCHAR(150) NOT NULL,
  phone VARCHAR(25),
  login VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  FOREIGN KEY (role_id) REFERENCES roles(id)
);

CREATE TABLE equipment_types (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE equipment_models (
  id INT AUTO_INCREMENT PRIMARY KEY,
  type_id INT NOT NULL,
  name VARCHAR(150) NOT NULL,
  UNIQUE (type_id, name),
  FOREIGN KEY (type_id) REFERENCES equipment_types(id)
);

CREATE TABLE statuses (
  id INT AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(30) NOT NULL UNIQUE,
  name VARCHAR(100) NOT NULL
);

CREATE TABLE fault_types (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE requests (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_number VARCHAR(40) NOT NULL UNIQUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  due_at DATETIME NULL,
  model_id INT NOT NULL,
  client_id INT NOT NULL,
  master_id INT NULL,
  status_id INT NOT NULL,
  fault_type_id INT NOT NULL,
  description TEXT NOT NULL,
  priority ENUM('low','normal','high') NOT NULL DEFAULT 'normal',
  repair_started_at DATETIME NULL,
  completed_at DATETIME NULL,
  work_report TEXT NULL,
  FOREIGN KEY (model_id) REFERENCES equipment_models(id),
  FOREIGN KEY (client_id) REFERENCES users(id),
  FOREIGN KEY (master_id) REFERENCES users(id),
  FOREIGN KEY (status_id) REFERENCES statuses(id),
  FOREIGN KEY (fault_type_id) REFERENCES fault_types(id),
  CHECK (completed_at IS NULL OR completed_at >= created_at),
  INDEX idx_requests_status (status_id)
);

CREATE TABLE comments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_id INT NOT NULL,
  author_id INT NOT NULL,
  body TEXT NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (request_id) REFERENCES requests(id),
  FOREIGN KEY (author_id) REFERENCES users(id)
);

CREATE TABLE request_parts (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_id INT NOT NULL,
  name VARCHAR(150) NOT NULL,
  quantity INT NOT NULL CHECK (quantity > 0),
  ordered_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (request_id) REFERENCES requests(id)
);

CREATE TABLE notifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_id INT NOT NULL,
  recipient_id INT NOT NULL,
  message VARCHAR(255) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  FOREIGN KEY (request_id) REFERENCES requests(id),
  FOREIGN KEY (recipient_id) REFERENCES users(id)
);

CREATE TABLE request_assistants (
  request_id INT NOT NULL,
  master_id INT NOT NULL,
  assigned_by INT NOT NULL,
  PRIMARY KEY (request_id, master_id),
  FOREIGN KEY (request_id) REFERENCES requests(id),
  FOREIGN KEY (master_id) REFERENCES users(id),
  FOREIGN KEY (assigned_by) REFERENCES users(id)
);

CREATE TABLE deadline_changes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_id INT NOT NULL,
  manager_id INT NOT NULL,
  old_due_at DATETIME NOT NULL,
  new_due_at DATETIME NOT NULL,
  agreement_note TEXT NOT NULL,
  changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (request_id) REFERENCES requests(id),
  FOREIGN KEY (manager_id) REFERENCES users(id),
  CHECK (new_due_at > old_due_at)
);

INSERT INTO roles (code, name) VALUES
 ('client','Клиент'),
 ('operator','Оператор'),
 ('master','Мастер'),
 ('manager','Менеджер');

INSERT INTO statuses (code, name) VALUES
 ('new','Новая заявка'),
 ('in_progress','В процессе ремонта'),
 ('waiting_parts','Ожидание запчастей'),
 ('ready','Готова к выдаче');

INSERT INTO equipment_types (name) VALUES
 ('Холодильник'),
 ('Стиральная машина'),
 ('Посудомоечная машина');

INSERT INTO equipment_models (type_id, name) VALUES
 (1, 'Bosch KGN39VL316'),
 (1, 'LG GA-B459CLWL'),
 (2, 'Samsung WW80T554DAN'),
 (3, 'Electrolux EEA917100L');

INSERT INTO fault_types (name) VALUES
 ('Не включается'),
 ('Протечка'),
 ('Не охлаждает / не греет'),
 ('Посторонний шум'),
 ('Другое');
