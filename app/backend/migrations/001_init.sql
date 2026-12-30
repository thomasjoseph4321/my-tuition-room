PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learner_profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  nickname TEXT NOT NULL DEFAULT 'Student',
  grade TEXT NOT NULL DEFAULT '7',
  board TEXT NOT NULL DEFAULT 'CBSE',
  preferred_language TEXT NOT NULL DEFAULT 'en',
  speech_speed REAL NOT NULL DEFAULT 1.0,
  short_explanations INTEGER NOT NULL DEFAULT 1,
  low_distraction INTEGER NOT NULL DEFAULT 1,
  movement_breaks INTEGER NOT NULL DEFAULT 1,
  encouragement TEXT NOT NULL DEFAULT 'gentle',
  continuous_mode INTEGER NOT NULL DEFAULT 1,
  mastery_needed INTEGER NOT NULL DEFAULT 2,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  user_defined INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS books (
  id TEXT PRIMARY KEY,
  subject_id TEXT NOT NULL,
  title TEXT NOT NULL,
  edition TEXT NOT NULL DEFAULT '',
  grade TEXT NOT NULL,
  language TEXT NOT NULL,
  file_hash TEXT,
  source_path TEXT,
  created_at TEXT NOT NULL,
  FOREIGN KEY (subject_id) REFERENCES subjects(id)
);

CREATE TABLE IF NOT EXISTS chapters (
  id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  number INTEGER NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'imported',
  estimated_minutes INTEGER NOT NULL DEFAULT 25,
  plan_version INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (book_id) REFERENCES books(id)
);

CREATE TABLE IF NOT EXISTS pages (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  page_number INTEGER NOT NULL,
  text TEXT NOT NULL,
  image_path TEXT,
  flags TEXT NOT NULL DEFAULT '[]',
  FOREIGN KEY (chapter_id) REFERENCES chapters(id)
);

CREATE TABLE IF NOT EXISTS sections (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  ordinal INTEGER NOT NULL,
  heading TEXT NOT NULL,
  body TEXT NOT NULL,
  page_start INTEGER,
  page_end INTEGER,
  mapped INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (chapter_id) REFERENCES chapters(id)
);

CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  section_id TEXT,
  ordinal INTEGER NOT NULL,
  text TEXT NOT NULL,
  page_start INTEGER,
  page_end INTEGER,
  heading TEXT,
  language TEXT,
  book_version TEXT,
  subject TEXT,
  grade TEXT,
  access_scope TEXT NOT NULL DEFAULT 'student',
  content_hash TEXT NOT NULL,
  token_estimate INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (chapter_id) REFERENCES chapters(id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  chunk_id UNINDEXED,
  chapter_id UNINDEXED,
  text,
  heading
);

CREATE TABLE IF NOT EXISTS teacher_keys (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  answer TEXT NOT NULL,
  rubric TEXT NOT NULL,
  hints TEXT NOT NULL,
  misconceptions TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  document_id TEXT,
  chapter_id TEXT,
  progress REAL NOT NULL DEFAULT 0,
  error TEXT,
  payload TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lesson_plans (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  status TEXT NOT NULL,
  plan_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  state TEXT NOT NULL,
  audio_state TEXT NOT NULL DEFAULT 'IDLE',
  state_version INTEGER NOT NULL DEFAULT 1,
  plan_version INTEGER NOT NULL DEFAULT 1,
  objective_index INTEGER NOT NULL DEFAULT 0,
  section_index INTEGER NOT NULL DEFAULT 0,
  board_json TEXT NOT NULL DEFAULT '[]',
  board_reveal INTEGER NOT NULL DEFAULT 0,
  language TEXT NOT NULL DEFAULT 'en',
  pending_question_id TEXT,
  pending_question_text TEXT,
  last_sentence TEXT,
  checkpoint_json TEXT NOT NULL DEFAULT '{}',
  doubt_stack_json TEXT NOT NULL DEFAULT '[]',
  hint_level INTEGER NOT NULL DEFAULT 0,
  mode TEXT NOT NULL DEFAULT 'continuous',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  chapter_id TEXT NOT NULL,
  objective_id TEXT,
  question_id TEXT,
  response TEXT NOT NULL,
  verdict TEXT NOT NULL,
  assisted INTEGER NOT NULL DEFAULT 0,
  hint_level INTEGER NOT NULL DEFAULT 0,
  misconception TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS progress (
  chapter_id TEXT NOT NULL,
  objective_id TEXT NOT NULL,
  coverage TEXT NOT NULL DEFAULT 'pending',
  mastery TEXT NOT NULL DEFAULT 'unknown',
  independent_correct INTEGER NOT NULL DEFAULT 0,
  skipped INTEGER NOT NULL DEFAULT 0,
  needs_revision INTEGER NOT NULL DEFAULT 0,
  last_session_id TEXT,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (chapter_id, objective_id)
);

CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  session_id TEXT,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY,
  chapter_id TEXT NOT NULL,
  session_id TEXT,
  report_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pin_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  success INTEGER NOT NULL
);

INSERT OR IGNORE INTO subjects(id, name, user_defined) VALUES
  ('math', 'Mathematics', 0),
  ('science', 'Science', 0),
  ('social', 'Social Science', 0),
  ('english', 'English', 0),
  ('hindi', 'Hindi', 0),
  ('malayalam', 'Malayalam', 0),
  ('cs', 'Computer Science', 0),
  ('sanskrit', 'Sanskrit', 0);
