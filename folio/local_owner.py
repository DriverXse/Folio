"""First-run and recovery require local interaction and an empty or enrolled account."""
import secrets
from flask import g, redirect, render_template, request, session
from werkzeug.security import generate_password_hash, check_password_hash
from .store import add_user


def register(app, need):
    @app.route('/owner/key',methods=['GET','POST'])
    def owner_key():
        from .business import is_admin
        need(is_admin(g.db,g.user),'Practice owner required.',403)
        if request.method=='GET':return render_template('key.html')
        user=g.db.execute('SELECT password FROM users WHERE id=?',(g.user['id'],)).fetchone()
        need(check_password_hash(user[0],request.form.get('password','')),'Check your current password.',403)
        proof=secrets.token_urlsafe(32)
        g.db.execute('INSERT OR REPLACE INTO recovery VALUES (?,?)',(g.user['id'],generate_password_hash(proof)))
        g.db.commit()
        return render_template('owner.html',mode='recover',proof=proof)

    @app.route('/owner/<mode>', methods=['GET','POST'])
    def owner(mode):
        need(mode in ('setup','recover'), 'Page unavailable.', 404)
        setup = mode == 'setup'
        if setup:
            need(not g.db.execute('SELECT 1 FROM users LIMIT 1').fetchone(),
                 'This workspace already has an account.', 409)
        if request.method == 'GET':
            return render_template('owner.html', mode=mode)
        form = request.form
        username = form.get('username','').strip()
        password = form.get('password','')
        need(0 < len(username) <= 100 and 12 <= len(password) <= 256 and
             password == form.get('confirm'), 'Check your username and enter matching passwords of 12–256 characters.')
        if setup:
            name = form.get('name','').strip()
            need(0 < len(name) <= 160, 'Enter the local owner name.')
            user = add_user(g.db, username, name, password)
            g.db.execute('INSERT INTO workspace_admins VALUES (?)',(user,))
        else:
            row = g.db.execute('SELECT u.id,r.proof FROM users u JOIN recovery r ON r.user=u.id JOIN workspace_admins a ON a.user=u.id WHERE u.username=?',(username,)).fetchone()
            need(row and check_password_hash(row['proof'],form.get('proof','')), 'Check the account and recovery key.',403)
            user = row['id']
            g.db.execute('UPDATE users SET password=?,generation=generation+1 WHERE id=?',(generate_password_hash(password),user))
        proof = secrets.token_urlsafe(32)
        g.db.execute('INSERT OR REPLACE INTO recovery VALUES (?,?)',(user,generate_password_hash(proof)))
        g.db.commit()
        session.clear()
        return render_template('owner.html', mode=mode, proof=proof)


