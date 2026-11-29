"""Frozen customer copies. Only explicitly projected document fields enter packages."""
import base64
import io
import json
import zipfile
from html import escape
from werkzeug.utils import secure_filename
from flask import g, Response, redirect, request, render_template, url_for
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from .business import profile, stamp
from .domain import REPORTS
from .reporting import report, section_selection, csv_report


def pdf(title,identifier,customer,sender,sections):
    buf=io.BytesIO()
    page=SimpleDocTemplate(buf,pagesize=A4,leftMargin=48,rightMargin=48,topMargin=62,bottomMargin=48,
                           title=title,author=sender.get('company') or 'Folio')
    styles=getSampleStyleSheet()
    style=ParagraphStyle('fact',fontName='Helvetica',fontSize=10,leading=14,spaceAfter=3,textColor=colors.HexColor('#202F27'))
    safe=lambda v:escape(str(v)).replace('\n','<br/>')
    flow=[Paragraph(safe(title),styles['Title']),Paragraph(safe(customer),style),Spacer(1,12)]
    for heading,rows in sections.items():
        flow.append(Paragraph(safe(heading),styles['Heading2']))
        for record in rows:
            for k,v in record.items():
                if v is not None and str(v)!='':
                    flow.append(Paragraph('<b>'+safe(k)+'</b> &nbsp; '+safe(v),style))
            flow.append(Spacer(1,6))
    def page_marks(canvas,doc):
        width,height=A4
        canvas.setFillColor(colors.HexColor('#202F27'))
        canvas.setFont('Helvetica',9)
        x=48
        if sender.get('logo'):
            image=ImageReader(io.BytesIO(base64.b64decode(sender['logo'][22:])))
            canvas.drawImage(image,x,height-43,42,24,preserveAspectRatio=True,mask='auto')
            x+=49
        def fit(value,max_width):
            while value and canvas.stringWidth(value,'Helvetica',9)>max_width:value=value[:-1]
            return value
        canvas.drawString(x,height-32,fit(sender.get('company') or 'Folio',230))
        canvas.drawRightString(width-48,height-32,fit(customer,235))
        canvas.setStrokeColor(colors.HexColor('#bec8b9'))
        canvas.line(48,height-46,width-48,height-46)
        canvas.drawString(48,26,fit(identifier,410))
        canvas.drawRightString(width-48,26,str(doc.page))
    page.build(flow,onFirstPage=page_marks,onLaterPages=page_marks)
    return buf.getvalue()


def commercial_pdf(doc,kind,ident,created):
    currency=doc['currency']
    money=lambda v:f'{v/100:,.2f} {currency}'
    sections={'Prepared by':[{k.replace('_',' ').title():v for k,v in doc['sender'].items() if k!='logo' and v}],
              'Customer':[{k.title():doc['customer'].get(k) for k in ('name','contact','email','billing','reference')}]}
    if kind=='Proposal':
        sections['Agreement']=[{'Scope':doc['scope'],'Deliverables':doc['outcome'],'Acceptance criteria':doc.get('criteria'),'Exclusions':doc.get('excluded'),'Prerequisites and assumptions':doc.get('conditions'),'Valid until':doc['valid_until'],'Pricing':doc['model'],'Time treatment':'Billable' if doc.get('default_billable',True) else 'Internal'}]
        sections['Price lines']=[{'Service or milestone':x['label'],'Quantity':x['qty'],'Unit price':money(x['unit']),'Amount':money(x['total'])} for x in doc['lines']]
        sections['Total']=[{'Estimate':money(doc['total']),'Cap':money(doc['cap']) if doc.get('cap') is not None else '',
                            'Expenses in cap':('Yes' if doc.get('cap_expenses') else 'No') if doc.get('cap') is not None else ''}]
    else:
        sections['Billing support']=[{'Period':doc['first']+' to '+doc['last'],'Pricing':doc['model'],'Milestone':doc.get('milestone_label'),'Corrects statement':doc.get('adjusts'),'Reason':doc.get('reason')}]
        sections['Included entries']=[{'Date':x['day'],'Description':x['label'],'Billable minutes':x['minutes'] if x['kind']=='Work' else '',
                                     'Hourly rate':money(x['unit'] if x.get('unit') is not None else doc['rate']) if x['kind']=='Work' and doc['model']!='Fixed price' else '',
                                     'Expense':money(x['cents']) if x['kind']=='Expense' else '', 'Expense approval':x.get('approval')} for x in doc['records']]
        sections['Reconciliation']=[{'Labor':money(doc['labor']),'Expenses':money(doc['expenses']),'Total':money(doc['total'])}]
    return pdf(doc['name'],f'{kind} #{ident}  |  {created[:10]}',doc['customer']['name'],doc['sender'],sections)


def freeze_commercial(db,kind,ident,doc,created):
    data=commercial_pdf(doc,kind,ident,created)
    db.execute('INSERT INTO commercial_files VALUES (?,?,?)',(kind,ident,data))
    if kind=='Statement':
        from .business import statement_csv
        db.execute('INSERT INTO commercial_files VALUES (?,?,?)',('Statement CSV',ident,statement_csv(doc,ident)))
    return data


def download(data,mime,name):
    return Response(data,mimetype=mime,headers={'Content-Disposition':f'attachment; filename="{name}"'})


def register(app,need,context):
    @app.route('/documents/<int:e>',methods=['GET','POST'])
    def snapshot(e):
        eng=context(e)
        if request.method=='GET':
            rows=g.db.execute('SELECT id,kind,created FROM snapshots WHERE engagement=? ORDER BY id DESC',(e,)).fetchall()
            available=g.db.execute("""SELECT 1 FROM snapshots s JOIN engagements e ON e.id=s.engagement
                JOIN grants a ON a.engagement=e.id WHERE e.client=? AND a.user=? LIMIT 1""",(eng['client'],g.user['id'])).fetchone()
            return render_template('snapshots.html',eng=eng,items=[eng],rows=rows,available=available)
        kind=request.form.get('type')
        need(kind in REPORTS,'Select a valid report.')
        doc=report(g.db,eng,eng['client_name'],kind,'External',section_selection(eng,kind))
        sender=profile(g.db)
        doc.update(sender=sender,created=stamp())
        if sender:
            doc['sections']={'Prepared by':[{k.replace('_',' ').title():v for k,v in sender.items() if k!='logo' and v}],**doc['sections']}
        ident=g.db.execute("INSERT INTO snapshots(engagement,created,kind,body,html) VALUES (?,?,?,'','')",(e,doc['created'],kind)).lastrowid
        doc['identifier']=f"{doc['code']} / {kind} #{ident} / {doc['created'][:10]}"
        html=render_template('portable.html',doc=doc)
        data=pdf(doc['engagement'],doc['identifier'],doc['client'],sender,doc['sections'])
        g.db.execute('UPDATE snapshots SET body=?,html=?,pdf=? WHERE id=?',(json.dumps(doc),html,data,ident))
        g.db.execute('INSERT INTO commercial_files VALUES (?,?,?)',('Report CSV',ident,csv_report(doc).encode('utf-8')))
        return redirect(url_for('snapshot',e=e),303)

    @app.get('/documents/<int:e>/<int:s>/<fmt>')
    def saved(e,s,fmt):
        context(e)
        row=g.db.execute('SELECT * FROM snapshots WHERE id=? AND engagement=?',(s,e)).fetchone()
        need(row and fmt in ('html','pdf','json','csv'),'Document unavailable.',404)
        name=f'Folio-{e}-{row["kind"]}-{s}.{fmt}'
        if fmt=='pdf':return download(row['pdf'],'application/pdf',name)
        if fmt=='html':return Response(row['html'],mimetype='text/html')
        if fmt=='csv':
            return download(saved_csv(row),'text/csv',name)
        return download(row['body'],'application/json',name)

    def saved_csv(row):
        frozen=g.db.execute("SELECT content FROM commercial_files WHERE kind='Report CSV' AND record=?",(row['id'],)).fetchone()
        return frozen[0] if frozen else csv_report(json.loads(row['body'])).encode('utf-8')

    @app.get('/documents/<int:e>/package')
    def handover_package(e):
        eng=context(e)
        rows=g.db.execute("""SELECT s.* FROM snapshots s JOIN engagements e ON e.id=s.engagement
            JOIN grants a ON a.engagement=e.id WHERE e.client=? AND a.user=? ORDER BY s.id""",(eng['client'],g.user['id'])).fetchall()
        need(rows,'Finalize at least one report before exporting.')
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as z:
            links=[]
            for row in rows:
                doc=json.loads(row['body'])
                base=f"engagement-{row['engagement']}/report-{row['id']}"
                z.writestr(base+'.html',row['html'])
                z.writestr(base+'.pdf',row['pdf'])
                z.writestr(base+'.json',row['body'])
                z.writestr(base+'.csv',saved_csv(row))
                links.append(f'<li><a href="{base}.html">{escape(doc["engagement"])} · {escape(doc["identifier"])}</a></li>')
            z.writestr('index.html','<!doctype html><meta charset="utf-8"><title>Folio handover</title><h1>'+escape(eng['client_name'])+'</h1><p>Finalized customer documents. Open these files locally. Workspace recovery requires a full local backup.</p><ul>'+''.join(links)+'</ul>')
        return download(buffer.getvalue(),'application/zip',f'Folio-{secure_filename(eng["client_name"])[:60]}-handover.zip')



