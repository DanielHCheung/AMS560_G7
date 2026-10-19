#!/usr/bin/env python3
"""Batch-scan original S2 JSONL gzip files with DuckDB; no full-corpus index.

Only matched papers, selected citation rows and run progress are stored on disk.
Resume with the same work directory. Outputs retain original columns and append CorpusIds and quality flags.
"""
import argparse
import csv
import json
import re
import time
from pathlib import Path

import duckdb

EDGES = ['source_doi','source_id','cited_paper_id','cited_doi','cited_title','is_influential','intents','contexts',
         'source_corpusid','cited_corpusid','citation_id','edge_status','contexts_status',
         'source_metadata_status','cited_metadata_status']
SENTENCES = ['hop','source_doi','cited_doi','cited_title','is_influential','context_sentence',
             'source_corpusid','cited_corpusid','citation_id']
QUALITY_COLUMNS = ['hop','source_doi','source_corpusid','observed_edges','valid_edges',
                   'unresolved_edges','valid_edges_missing_contexts',
                   'valid_edges_missing_target_metadata','missing_context_ratio','observed_edges_missing_contexts']
PAPER_READER = """read_json(?, format='newline_delimited', compression='gzip',
 columns={corpusid:'BIGINT',externalids:'JSON',url:'VARCHAR',title:'VARCHAR',citationcount:'BIGINT'},
 maximum_object_size=?)"""
CIT_READER = """read_json(?, format='newline_delimited', compression='gzip',
 columns={citationid:'BIGINT',citingcorpusid:'BIGINT',citedcorpusid:'BIGINT',
 isinfluential:'BOOLEAN',contexts:'JSON',intents:'JSON'},maximum_object_size=?)"""
# FIX: this regex previously only stripped a protocol-prefixed "https://doi.org/"
# or a "doi:" prefix, while the Python-side clean_doi() below also strips a
# *bare* "doi.org/10.xxxx" (no scheme). Any S2 metadata record whose
# externalids.DOI happened to be stored as bare "doi.org/..." would fail to
# match a candidate DOI cleaned by clean_doi(), and would be silently dropped
# from every join -- no error, just missing rows. The two must stay
# byte-for-byte equivalent in behavior. Also unified "doi:[ ]*" -> "doi:\s*"
# to match Python's \s* (whitespace, not just literal spaces).
NORMAL_DOI = r"lower(trim(regexp_replace(json_extract_string(externalids,'$.DOI'), '^(https?://(dx[.])?doi[.]org/|(dx[.])?doi[.]org/|doi:\s*)', '', 'i')))"
PAPER_PROJECTION = f"""corpusid,{NORMAL_DOI},title,
 nullif(regexp_extract(url,'/paper/([a-fA-F0-9]{{40}})([/?#]|$)',1),''),citationcount"""


def log(message):
    print(f'[{time.strftime("%H:%M:%S")}] {message}',flush=True)


def positive(value):
    n=int(value)
    if n<1:raise argparse.ArgumentTypeError('Must be positive')
    return n


def ratio(value):
    n=float(value)
    if not 0<=n<=1:raise argparse.ArgumentTypeError("Must be between 0 and 1")
    return n


def has_context(value):
    """Nulls, empty lists and whitespace-only strings are missing contexts."""
    return any(flatten(decode(value)))


def clean_doi(value):
    if not value:return None
    # Python-side DOI normalization. Must stay equivalent to NORMAL_DOI above:
    # strips "https://doi.org/", bare "doi.org/", and "doi:" prefixes.
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|(?:dx\.)?doi\.org/|doi:\s*)','',value.strip(),flags=re.I).strip().lower() or None


def flatten(value):
    if isinstance(value,str):
        if value.strip():yield value
    elif isinstance(value,list):
        for part in value:yield from flatten(part)


def decode(value):
    return json.loads(value) if isinstance(value,str) else value


def files(folder):
    entries=sorted(Path(folder).resolve().glob('*.gz'))
    # AppleDouble ._ files are metadata, even when their names end with .gz.
    paths=[p for p in entries if p.is_file() and not p.name.startswith('.')]
    skipped=len(entries)-len(paths)
    if skipped:log(f'Ignored {skipped} metadata/non-data entries in {folder}')
    if not paths:raise ValueError(f'No gzip files in {folder}')
    return paths


def signature(path):
    stat=path.stat()
    return [str(path.resolve()),stat.st_size,stat.st_mtime_ns]


def done(con,phase):
    return con.execute('SELECT 1 FROM phases WHERE name=?',[phase]).fetchone() is not None


def transaction(con,fn):
    con.execute('BEGIN')
    try:fn();con.execute('COMMIT')
    except BaseException:con.execute('ROLLBACK');raise


def scan(con,phase,paths,sql,object_bytes):
    for i,path in enumerate(paths,1):
        if con.execute('SELECT 1 FROM scanned WHERE phase=? AND path=?',[phase,str(path)]).fetchone():
            log(f'{phase} {i}/{len(paths)} SKIP {path.name}')
            continue
        started=time.monotonic()
        before=signature(path)
        log(f'{phase} {i}/{len(paths)} READ {path.name}')
        def apply():
            con.execute(sql,[str(path),object_bytes])
            if signature(path)!=before:raise ValueError(f'Input changed while reading: {path}')
            con.execute('INSERT INTO scanned VALUES (?,?)',[phase,str(path)])
        transaction(con,apply)
        log(f'{phase} {i}/{len(paths)} DONE {time.monotonic()-started:.1f}s')
    con.execute('INSERT INTO phases VALUES (?) ON CONFLICT DO NOTHING',[phase])
    con.execute('CHECKPOINT')


def export(con,args,original_columns):
    """Export identifiable graph edges and keep unresolved rows separately."""
    output=args.output_dir
    output.mkdir(parents=True,exist_ok=True)
    has_quality=con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name='candidate_quality'").fetchone()[0]>0
    quality_fields=['observed_reference_rows','missing_context_edges','missing_context_ratio','quality_status'] if has_quality else []
    columns=list(dict.fromkeys(original_columns+['clean_doi','corpusid','citation_count','citation_status']+quality_fields))
    for name,table,ranked in [('candidate_citation_counts.csv','ranked',False),('top_n_papers.csv','top_papers',True)]:
        with (output/name).open('w',newline='',encoding='utf-8') as file:
            writer=csv.DictWriter(file,fieldnames=(['rank']+[x for x in columns if x!='rank']) if ranked else columns,extrasaction='ignore')
            writer.writeheader()
            extra=',q.observed_edges,q.missing_context_edges,q.missing_context_ratio,q.quality_status' if has_quality else ''
            join=' LEFT JOIN candidate_quality q ON q.doi=r.doi' if has_quality else ''
            cursor=con.execute(f'SELECT r.doi,r.fields,r.cid,r.citation_count,r.status,r.rank{extra} FROM {table} r{join} ORDER BY r.rank')
            while batch:=cursor.fetchmany(2000):
                for record in batch:
                    key,raw,cid,count,status,rank=record[:6]
                    row=json.loads(raw);row.update(clean_doi=key,corpusid=cid,citation_count=count,citation_status=status)
                    if has_quality:row.update(zip(quality_fields,record[6:]))
                    if ranked:row['rank']=rank
                    writer.writerow(row)

    if has_quality:
        with (output/'candidate_reference_quality.csv').open('w',newline='',encoding='utf-8') as file:
            writer=csv.writer(file)
            writer.writerow(['doi','corpusid','observed_reference_rows','missing_context_edges','missing_context_ratio','quality_status'])
            cursor=con.execute('SELECT * FROM candidate_quality ORDER BY doi')
            while batch:=cursor.fetchmany(2000):writer.writerows(batch)

    def csv_writer(stack,name,columns):
        file=stack.enter_context((output/name).open('w',newline='',encoding='utf-8'))
        writer=csv.DictWriter(file,fieldnames=columns);writer.writeheader()
        return writer

    # Counters describe observed rows, not all real-world references.
    totals={'observed_edges':0,'valid_edges':0,'unresolved_edges':0,
            'context_sentences':0,'unresolved_context_sentences':0,
            'valid_edges_missing_contexts':0,'edges_missing_target_metadata':0}
    from contextlib import ExitStack
    with ExitStack() as stack:
        sentences=csv_writer(stack,'contexts_sentences.csv',SENTENCES)
        unresolved_sentences=csv_writer(stack,'contexts_sentences_unresolved.csv',SENTENCES)
        quality=csv_writer(stack,'reference_quality.csv',QUALITY_COLUMNS)
        for hop in range(1,args.hops+1):
            edges=csv_writer(stack,f'k{hop}_edges.csv',EDGES)
            unresolved=csv_writer(stack,f'k{hop}_edges_unresolved.csv',EDGES)
            cursor=con.execute('''SELECT src.doi,src.paper_id,s.fields,e.citing,e.cited,
                dst.doi,dst.paper_id,dst.title,e.influential,e.contexts,e.intents,
                e.citation_id,src.cid,dst.cid
                FROM selected_edges e LEFT JOIN metadata src ON src.cid=e.citing
                LEFT JOIN metadata dst ON dst.cid=e.cited
                LEFT JOIN seeds s ON s.cid=e.citing
                WHERE e.hop=? ORDER BY e.citing,e.citation_id''',[hop])
            current=None
            group=None

            def finish_group():
                if group is not None:
                    n=group['observed_edges']
                    group['missing_context_ratio']=round(group['observed_edges_missing_contexts']/n,6) if n else ''
                    quality.writerow(group)

            while batch:=cursor.fetchmany(2000):
                for source_doi,source_pid,seed_fields,source_cid,target,cited_doi,pid,title,flag,raw_contexts,raw_intents,citation_id,source_meta,target_meta in batch:
                    seed=json.loads(seed_fields) if seed_fields else {}
                    # The seed DOI and CorpusId are already known even if the
                    # metadata join fails. Never invent a DOI for other nodes.
                    source_doi=source_doi or (clean_doi(seed.get('OriginalPaperDOI')) if hop==1 else None)
                    record_id=str(seed.get('Record ID') or '').strip() if hop==1 else ''
                    source_id=record_id or source_pid or (f'CorpusId:{source_cid}' if source_cid is not None else '')
                    contexts=list(flatten(decode(raw_contexts)))
                    intents=list(dict.fromkeys(flatten(decode(raw_intents))))
                    source_known=source_cid is not None and source_cid>0
                    target_known=target is not None and target>0
                    status='VALID' if source_known and target_known else ('UNRESOLVED_SOURCE' if not source_known else 'UNRESOLVED_TARGET')
                    valid=status=='VALID'
                    row=dict(source_doi=source_doi,source_id=source_id,cited_paper_id=pid,
                        cited_doi=cited_doi,cited_title=title,is_influential='' if flag is None else ('TRUE' if flag else 'FALSE'),
                        intents=';'.join(intents),contexts=' ||| '.join(contexts),
                        source_corpusid=source_cid,cited_corpusid=target,citation_id=citation_id,
                        edge_status=status,contexts_status='PRESENT' if contexts else 'MISSING',
                        source_metadata_status='FOUND' if source_meta is not None else 'NOT_IN_LOCAL_DATA',
                        cited_metadata_status=('FOUND' if target_meta is not None else 'NOT_IN_LOCAL_DATA') if target_known else 'UNRESOLVED_ID')
                    (edges if valid else unresolved).writerow(row)
                    totals['observed_edges']+=1
                    totals['valid_edges' if valid else 'unresolved_edges']+=1
                    if valid and not contexts:totals['valid_edges_missing_contexts']+=1
                    if target_known and target_meta is None:totals['edges_missing_target_metadata']+=1
                    if source_cid!=current or group is None:
                        finish_group();current=source_cid
                        group=dict(hop=hop,source_doi=source_doi,source_corpusid=source_cid,
                            observed_edges=0,valid_edges=0,unresolved_edges=0,
                            valid_edges_missing_contexts=0,valid_edges_missing_target_metadata=0,observed_edges_missing_contexts=0)
                    group['observed_edges']+=1
                    group['observed_edges_missing_contexts']+=int(not contexts)
                    group['valid_edges' if valid else 'unresolved_edges']+=1
                    group['valid_edges_missing_contexts']+=int(valid and not contexts)
                    group['valid_edges_missing_target_metadata']+=int(valid and target_meta is None)
                    for sentence in contexts:
                        sentence_row={k:row[k] for k in ('source_doi','cited_doi','cited_title','is_influential','source_corpusid','cited_corpusid','citation_id')}
                        sentence_row.update(hop=hop,context_sentence=sentence)
                        (sentences if valid else unresolved_sentences).writerow(sentence_row)
                        totals['context_sentences' if valid else 'unresolved_context_sentences']+=1
            finish_group()
    unknown=con.execute("SELECT count(*) FROM ranked WHERE status!='OK'").fetchone()[0]
    summary={'top_n':args.top_n,'hops':args.hops,**totals,
        'edges':totals['valid_edges'],'sentences':totals['context_sentences'],
        'unknown_candidate_counts':unknown,'ranking_complete':unknown==0,
        'work_dir':str(args.work_dir.resolve()),'paper_scans':2,'citation_scans_max':args.hops,
        'export_policy':'Keep CorpusId-identifiable edges; preserve unresolved rows in separate CSVs'}
    if has_quality:
        summary.update(max_context_missing_ratio=getattr(args,'max_context_missing_ratio',None),
            candidate_quality_eligible=con.execute("SELECT count(*) FROM candidate_quality WHERE quality_status='ELIGIBLE'").fetchone()[0],
            selected_root_papers=con.execute('SELECT count(*) FROM top_papers').fetchone()[0],
            selection_policy='Candidate reference quality filter, then citationcount top N, then recursive expansion')
    if getattr(args,'export_only',False):
        summary.update(export_mode='reexport_only',gzip_files_read_this_invocation=0)
    (output/'run_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    log(f"OUTPUT {output}: {totals['valid_edges']:,} valid edges; {totals['unresolved_edges']:,} unresolved rows preserved")

def run(args):
    paper_files,cit_files=files(args.papers_dir),files(args.citations_dir)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    args.work_dir=args.work_dir or args.output_dir/'scan_work'
    args.work_dir.mkdir(parents=True,exist_ok=True)
    spill=(args.temp_dir or args.work_dir/'spill').resolve();spill.mkdir(parents=True,exist_ok=True)
    inputs={'version':2,'csv':signature(Path(args.csv)),'papers':[signature(p) for p in paper_files],
            'citations':[signature(p) for p in cit_files],'top_n':args.top_n,'hops':args.hops,
            'limit':args.limit,'subject_pattern':args.subject_pattern,
            'max_context_missing_ratio':args.max_context_missing_ratio}
    manifest=args.work_dir/'inputs.json'
    if manifest.exists():
        previous=json.loads(manifest.read_text())
        # Older versions included AppleDouble files in the resume manifest.
        # Removing only these entries does not change the actual dataset.
        for group in ('papers','citations'):
            previous[group]=[item for item in previous[group]
                             if not Path(item[0]).name.startswith('.')]
        if previous!=inputs:
            raise ValueError('Inputs or selection parameters changed; choose a new --work-dir')
    manifest.write_text(json.dumps(inputs,indent=2))
    con=duckdb.connect(str(args.work_dir/'matched.duckdb'),config={
        'memory_limit':args.memory_limit,'threads':str(args.threads),
        'temp_directory':str(spill),'preserve_insertion_order':'false'})
    try:
        con.execute('CREATE TABLE IF NOT EXISTS phases(name VARCHAR PRIMARY KEY)')
        con.execute('CREATE TABLE IF NOT EXISTS scanned(phase VARCHAR,path VARCHAR,PRIMARY KEY(phase,path))')
        con.execute('CREATE TABLE IF NOT EXISTS candidates(doi VARCHAR PRIMARY KEY,fields VARCHAR,seq BIGINT)')
        con.execute('''CREATE TABLE IF NOT EXISTS metadata(cid BIGINT PRIMARY KEY,doi VARCHAR,title VARCHAR,
            paper_id VARCHAR,citation_count BIGINT)''')
        con.execute('''CREATE TABLE IF NOT EXISTS selected_edges(hop INTEGER,citation_id BIGINT,citing BIGINT,
            cited BIGINT,influential BOOLEAN,contexts JSON,intents JSON,PRIMARY KEY(hop,citation_id))''')
        with Path(args.csv).open(newline='',encoding='utf-8-sig') as inp:
            reader=csv.DictReader(inp);columns=reader.fieldnames or []
            subject='Subject2' if 'Subject2' in columns else 'Subject'
            if subject not in columns or 'OriginalPaperDOI' not in columns:
                raise ValueError('CSV requires Subject/Subject2 and OriginalPaperDOI')
            if not done(con,'candidates'):
                def load():
                    seen=set();batch=[]
                    for row in reader:
                        key=clean_doi(row.get('OriginalPaperDOI'))
                        if args.subject_pattern not in (row.get(subject) or '') or not key or key in seen:continue
                        seen.add(key);batch.append((key,json.dumps(row,ensure_ascii=False),len(seen)))
                        if len(batch)>=1000:
                            con.executemany('INSERT INTO candidates VALUES (?,?,?)',batch);batch=[]
                        if args.limit and len(seen)>=args.limit:break
                    if batch:con.executemany('INSERT INTO candidates VALUES (?,?,?)',batch)
                    con.execute("INSERT INTO phases VALUES ('candidates')")
                transaction(con,load)
        if not done(con,'root_papers'):
            scan(con,'root_papers',paper_files,f'''INSERT OR REPLACE INTO metadata
                SELECT {PAPER_PROJECTION} FROM {PAPER_READER}
                WHERE {NORMAL_DOI} IN (SELECT doi FROM candidates)''',args.max_object_mb*1024*1024)
        # Scan all matched candidates before selecting top N. Raw gzip files
        # remain unchanged; only candidate citation rows are stored locally.
        if not done(con,'candidate_mapping'):
            def map_candidates():
                con.execute('''CREATE TABLE candidate_papers AS SELECT c.doi,m.cid
                    FROM candidates c LEFT JOIN metadata m ON m.doi=c.doi
                    QUALIFY row_number() OVER(PARTITION BY c.doi
                        ORDER BY m.citation_count DESC NULLS LAST,m.cid)=1''')
                con.execute('CREATE TABLE candidate_edges AS SELECT * FROM selected_edges WHERE false')
                con.execute('ALTER TABLE candidate_edges ADD PRIMARY KEY(hop,citation_id)')
                con.execute("INSERT INTO phases VALUES ('candidate_mapping')")
            transaction(con,map_candidates)
        if not done(con,'candidate_references'):
            scan(con,'candidate_references',cit_files,f'''INSERT OR IGNORE INTO candidate_edges
                SELECT 1,citationid,citingcorpusid,citedcorpusid,isinfluential,contexts,intents
                FROM {CIT_READER} WHERE citingcorpusid IN
                (SELECT cid FROM candidate_papers WHERE cid>0)''',args.max_object_mb*1024*1024)
        if not done(con,'candidate_quality'):
            con.create_function('has_context',has_context,['VARCHAR'],'BOOLEAN',null_handling='special')
            def measure():
                con.execute('''CREATE TABLE candidate_quality AS WITH counts AS (
                    SELECT citing cid,count(*) observed_edges,
                        count(*) FILTER(WHERE NOT has_context(contexts::VARCHAR)) missing_context_edges
                    FROM candidate_edges GROUP BY citing)
                    SELECT p.doi,p.cid,coalesce(c.observed_edges,0) observed_edges,
                        coalesce(c.missing_context_edges,0) missing_context_edges,
                        c.missing_context_edges::DOUBLE/c.observed_edges missing_context_ratio,
                        CASE WHEN p.cid IS NULL OR p.cid<=0 THEN 'NO_CORPUS_ID'
                             WHEN c.observed_edges IS NULL THEN 'NO_REFERENCE_ROWS'
                             WHEN c.missing_context_edges::DOUBLE/c.observed_edges>?
                                 THEN 'EXCLUDED_MISSING_CONTEXTS' ELSE 'ELIGIBLE' END quality_status
                    FROM candidate_papers p LEFT JOIN counts c ON c.cid=p.cid''',
                    [args.max_context_missing_ratio])
                con.execute("INSERT INTO phases VALUES ('candidate_quality')")
            transaction(con,measure)
        if not done(con,'ranking'):
            def rank():
                con.execute('''CREATE TABLE ranked AS WITH matched AS (
                    SELECT c.doi,c.fields,m.cid,CASE WHEN m.citation_count>=0 THEN m.citation_count ELSE -1 END citation_count,
                    CASE WHEN m.cid IS NULL THEN 'NOT_IN_LOCAL_DATA'
                         WHEN m.citation_count IS NULL OR m.citation_count<0 THEN 'NO-CITATION-COUNT' ELSE 'OK' END status
                    FROM candidates c LEFT JOIN metadata m ON m.doi=c.doi
                    QUALIFY row_number() OVER(PARTITION BY c.doi ORDER BY m.citation_count DESC NULLS LAST,m.cid)=1)
                    SELECT *,row_number() OVER(ORDER BY citation_count DESC,doi) rank FROM matched''')
                con.execute('''CREATE TABLE top_papers AS SELECT * FROM (SELECT r.* EXCLUDE(rank),
                    row_number() OVER(ORDER BY r.citation_count DESC,r.doi) rank
                    FROM ranked r JOIN candidate_quality q ON q.doi=r.doi
                    WHERE q.quality_status='ELIGIBLE') eligible
                    WHERE rank<=?''',[args.top_n])
                con.execute('''CREATE TABLE seeds AS SELECT cid,arg_min(fields,rank) fields FROM top_papers
                    WHERE cid IS NOT NULL GROUP BY cid''')
                con.execute('CREATE TABLE visited(cid BIGINT PRIMARY KEY)')
                con.execute('INSERT INTO visited SELECT cid FROM seeds')
                con.execute('CREATE TABLE frontier(hop INTEGER,cid BIGINT,PRIMARY KEY(hop,cid))')
                con.execute('INSERT INTO frontier SELECT 1,cid FROM seeds')
                con.execute('''INSERT INTO selected_edges SELECT e.* FROM candidate_edges e
                    WHERE e.citing IN(SELECT cid FROM seeds)''')
                con.execute("INSERT INTO phases VALUES ('hop_1')")
                con.execute("INSERT INTO phases VALUES ('ranking')")
            transaction(con,rank)
        n,unknown=con.execute("SELECT count(*),count(*) FILTER(WHERE status!='OK') FROM ranked").fetchone()
        eligible=con.execute("SELECT count(*) FROM candidate_quality WHERE quality_status='ELIGIBLE'").fetchone()[0]
        selected=con.execute('SELECT count(*) FROM top_papers').fetchone()[0]
        log(f'Candidates={n:,}, quality eligible={eligible:,}, selected Top N={selected:,}, unknown counts={unknown:,}')
        log(f'Contexts missing threshold={args.max_context_missing_ratio:.0%}; candidate references scanned before ranking')
        if unknown:log('WARNING: Unknown counts=-1; ranking is provisional')
        for hop in range(1,args.hops+1):
            phase=f'hop_{hop}'
            count=con.execute('SELECT count(*) FROM frontier WHERE hop=?',[hop]).fetchone()[0]
            log(f'Hop {hop}: {count:,} unique source CorpusIds; '+
                ('reuse selected candidate reference rows' if hop==1 else 'batch scan across citation files'))
            if count and not done(con,phase):
                scan(con,phase,cit_files,f'''INSERT OR IGNORE INTO selected_edges
                    SELECT {hop},citationid,citingcorpusid,citedcorpusid,isinfluential,contexts,intents
                    FROM {CIT_READER} WHERE citingcorpusid IN
                    (SELECT cid FROM frontier WHERE hop={hop})''',args.max_object_mb*1024*1024)
            elif not done(con,phase):
                con.execute('INSERT INTO phases VALUES (?)',[phase])
            if hop<args.hops and not done(con,phase+'_frontier'):
                def advance():
                    con.execute('''INSERT INTO frontier SELECT ?,cited FROM selected_edges
                        WHERE hop=? AND cited>0 AND cited NOT IN(SELECT cid FROM visited)
                        GROUP BY cited''',[hop+1,hop])
                    con.execute('INSERT INTO visited SELECT cid FROM frontier WHERE hop=?',[hop+1])
                    con.execute('INSERT INTO phases VALUES (?)',[phase+'_frontier'])
                transaction(con,advance)
        if not done(con,'enrichment'):
            con.execute('''CREATE OR REPLACE TABLE needed AS SELECT citing cid FROM selected_edges
                UNION SELECT cited FROM selected_edges WHERE cited IS NOT NULL''')
            scan(con,'enrichment',paper_files,f'''INSERT OR REPLACE INTO metadata
                SELECT {PAPER_PROJECTION} FROM {PAPER_READER}
                WHERE corpusid IN(SELECT cid FROM needed)''',args.max_object_mb*1024*1024)
        con.execute('CHECKPOINT')
        export(con,args,columns)
    finally:con.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv',default='retraction_watch.csv')
    parser.add_argument('--papers-dir',type=Path,default=Path('/Volumes/Ventoy/_DB2'))
    parser.add_argument('--citations-dir',type=Path,default=Path('/Volumes/Ventoy/_cit'))
    parser.add_argument('--top-n',type=positive,default=1000)
    parser.add_argument('--max-context-missing-ratio',type=ratio,default=0.30,
                        help='Exclude candidates above this ratio before top-N ranking (0..1; default 0.30)')
    parser.add_argument('--hops',type=positive,default=2)
    parser.add_argument('--threads',type=positive,default=4)
    parser.add_argument('--limit',type=positive)
    parser.add_argument('--subject-pattern',default='(BLS)',help='Literal substring in Subject2/Subject')
    parser.add_argument('--output-dir',type=Path,default=Path('output'))
    parser.add_argument('--work-dir',type=Path,help='Resume directory; stores matched records only')
    parser.add_argument('--temp-dir',type=Path,help='DuckDB spill directory; preferably SSD')
    parser.add_argument('--memory-limit',default='8GB')
    parser.add_argument('--max-object-mb',type=positive,default=32)
    args=parser.parse_args(argv)
    try:run(args)
    except KeyboardInterrupt:log('Interrupted; rerun with the same work directory to resume');return 130
    except Exception as exc:log(f'ERROR: {type(exc).__name__}: {exc}');return 1
    return 0


if __name__=='__main__':raise SystemExit(main())