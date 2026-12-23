CREATE TABLE IF NOT EXISTS course_experiment (
  run_id VARCHAR(64) PRIMARY KEY, kind VARCHAR(32) NOT NULL, state VARCHAR(20) NOT NULL,
  completed INT NOT NULL, total INT NOT NULL, manifest JSON NOT NULL,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS course_trial (
  run_id VARCHAR(64) NOT NULL, case_id VARCHAR(80) NOT NULL, mode VARCHAR(30) NOT NULL,
  record_json JSON NOT NULL, PRIMARY KEY(run_id, case_id, mode),
  FOREIGN KEY (run_id) REFERENCES course_experiment(run_id)
);
CREATE TABLE IF NOT EXISTS course_score (
  run_id VARCHAR(64) NOT NULL, case_id VARCHAR(80) NOT NULL, mode VARCHAR(30) NOT NULL,
  scorer VARCHAR(64) NOT NULL, score_json JSON NOT NULL, PRIMARY KEY(run_id, case_id, mode, scorer),
  FOREIGN KEY (run_id,case_id,mode) REFERENCES course_trial(run_id,case_id,mode)
);
CREATE TABLE IF NOT EXISTS course_model (
  model_id VARCHAR(80) PRIMARY KEY, configuration JSON NOT NULL,
  registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
