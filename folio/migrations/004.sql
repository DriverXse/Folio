ALTER TABLE snapshots ADD COLUMN pdf BLOB;
CREATE TABLE commercial_files(kind TEXT NOT NULL,record INTEGER NOT NULL,content BLOB NOT NULL,PRIMARY KEY(kind,record));
PRAGMA user_version=4;
