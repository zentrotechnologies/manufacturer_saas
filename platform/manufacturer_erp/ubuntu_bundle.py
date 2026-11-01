"""Render review artifacts only; never install, enable or restart services."""
import json
import re
from pathlib import Path, PurePosixPath


def render_bundle(base, *, domain, app_root, static_root, media_root, app_user, backup_user, backup_time):
    if not isinstance(domain,str) or len(domain)>253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',domain):
        raise ValueError('Use one lowercase DNS hostname without scheme, port or wildcard.')
    paths=[]
    for value in [app_root,static_root,media_root]:
        if not isinstance(value,str) or not re.fullmatch(r'/[A-Za-z0-9_./-]+',value) or '//' in value or any(part in ['.','..'] for part in value.split('/')):
            raise ValueError('Use clean absolute Unix directories without spaces, dot segments or configuration syntax.')
        paths.append(PurePosixPath(value))
    protected=[PurePosixPath(value) for value in ['/etc','/proc','/sys','/dev','/run','/tmp','/var/tmp','/home','/root']]
    if any(path.is_relative_to(directory) for path in paths for directory in protected):
        raise ValueError('Choose persistent application directories outside protected system, home and temporary locations.')
    if any(a.is_relative_to(b) or b.is_relative_to(a) for index,a in enumerate(paths) for b in paths[index+1:]):
        raise ValueError('Application source, public static and private media directories must not overlap.')
    for user in [app_user,backup_user]:
        if not isinstance(user,str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,30}',user) or user in ['root','www-data','postgres']:
            raise ValueError('Choose dedicated unprivileged application and backup account names.')
    if app_user==backup_user:
        raise ValueError('Backup and application processes require different Unix accounts.')
    if not isinstance(backup_time,str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',backup_time):
        raise ValueError('Choose the daily backup time explicitly as HH:MM in Asia/Kolkata.')
    values={'DOMAIN':domain,'APP_ROOT':str(paths[0]),'STATIC_ROOT':str(paths[1]),'MEDIA_ROOT':str(paths[2]),
            'APP_USER':app_user,'BACKUP_USER':backup_user,'BACKUP_TIME':backup_time}
    files={}
    for source in sorted((Path(base)/'deploy/ubuntu/templates').glob('*.template')):
        content=source.read_text(encoding='utf-8')
        for key,value in values.items():content=content.replace('__'+key+'__',value)
        if re.search(r'__[A-Z_]+__',content):raise ValueError('An unresolved deployment template value remains.')
        files[source.name.removesuffix('.template')]=content
    if len(files)!=6:raise ValueError('Deployment template package is incomplete.')
    files['review-manifest.json']=json.dumps({'status':'review_only_not_installed','values':values,
        'requires':['real TLS certificate','private runtime and maintenance environments','separate Unix accounts and media ACLs',
                    'matching PostgreSQL clients','Linux Gunicorn dependencies','nginx -t','systemd-analyze verify',
                    'Redis and SMTP acceptance','actual scheduled backup and recovery acceptance']},indent=2)+'\n'
    return files
