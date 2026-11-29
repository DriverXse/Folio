CREATE TABLE workspace_admins(user INTEGER PRIMARY KEY REFERENCES users);
CREATE TABLE consultant_profile(id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, title TEXT NOT NULL, company TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL, company_ref TEXT NOT NULL);
CREATE TABLE client_details(client INTEGER PRIMARY KEY REFERENCES clients, contact TEXT NOT NULL, email TEXT NOT NULL, billing TEXT NOT NULL, reference TEXT NOT NULL);
CREATE TABLE quotes(id INTEGER PRIMARY KEY, client INTEGER NOT NULL REFERENCES clients, replaces INTEGER UNIQUE REFERENCES quotes, engagement INTEGER UNIQUE REFERENCES engagements, state TEXT NOT NULL DEFAULT 'Draft' CHECK(state IN ('Draft','Issued','Accepted','Superseded')), payload TEXT NOT NULL, created TEXT NOT NULL, accepted TEXT NOT NULL DEFAULT '');
CREATE TABLE billing_runs(id INTEGER PRIMARY KEY, engagement INTEGER NOT NULL REFERENCES engagements, start TEXT NOT NULL, end TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE time_records(id INTEGER PRIMARY KEY, engagement INTEGER NOT NULL REFERENCES engagements, user INTEGER NOT NULL REFERENCES users, day TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('Work','Expense')), label TEXT NOT NULL, minutes INTEGER NOT NULL CHECK(minutes>=0), cents INTEGER NOT NULL CHECK(cents>=0), billable INTEGER NOT NULL CHECK(billable IN (0,1)), billing_run INTEGER REFERENCES billing_runs);
CREATE INDEX time_records_engagement ON time_records(engagement,day);
PRAGMA user_version=2;

