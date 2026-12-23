"""Private, per-checkout MySQL instance. Never connect to the system server."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from public_assets import ROOT, STATE, load
from public_pages import write, LEVELS

sys.path.insert(0,str(ROOT))
from dotenv import dotenv_values

SCHEMA = "finsight_course_v1"
APP = "fs_course_app"
READER = "fs_course_reader"
HOME = STATE/"mysql"
ENV = ROOT/".env"
SETUP = STATE/"installation.json"


def config():
    STATE.mkdir(parents=True,exist_ok=True)
    if not SETUP.exists():
        if ENV.exists() or HOME.exists():
            raise RuntimeError("Use a fresh directory. Existing .env or database is protected.")
        ports = dict(DB_PORT=23317,REDIS_PORT=26389,RABBITMQ_PORT=25688,
                     COURSE_DIST_PORT=25689,API_PORT=28129,SERVER_PORT=28290,COURSE_UI_PORT=25210)
        offset=int(os.getenv("FINSIGHT_PORT_OFFSET","0"))
        if not 0 <= offset <= 30000:
            raise ValueError("Invalid local port offset")
        ports={k: p+offset for k,p in ports.items()}
        for k,p in ports.items():
            with socket.socket() as sock:
                try:
                    sock.bind(("127.0.0.1",p))
                except OSError as ex:
                    raise RuntimeError(f"Port {p} is busy. No existing service will be touched.") from ex
        private=dict(token=secrets.token_hex(12),root="R8!"+secrets.token_hex(22),ports=ports)
        write(SETUP,private)
    cfg = load(SETUP)
    if not ENV.exists():
        settings = dict(dotenv_values(ROOT/".env.example"))
        settings.update({k:str(v)for k,v in cfg["ports"].items()})
        url="http://127.0.0.1:"
        for k in ["JWT_SECRET","INTERNAL_API_TOKEN","DB_PASSWORD","SQL_DB_PASSWORD","RABBITMQ_PASSWORD","REDIS_PASSWORD","ADMIN_PASSWORD"]:
            settings[k]="Fs7"+secrets.token_hex(24)
        settings.update(PUBLIC_INSTALL_ID=cfg["token"],MYSQL_HOST="127.0.0.1",DB_HOST="127.0.0.1",
            MYSQL_PORT=settings["DB_PORT"],MYSQL_PASSWORD=settings["DB_PASSWORD"],
            CHROMA_DB_PATH="data/chroma_public",LLM_MAX_TOKENS="3072",
            VITE_API_BASE_URL=url+settings["SERVER_PORT"],VITE_API_PROXY_TARGET=url+settings["SERVER_PORT"],
            AGENT_BASE_URL=url+settings["API_PORT"],CORS_ALLOWED_ORIGINS=url+settings["COURSE_UI_PORT"],
            COURSE_RABBIT_NAME="fs_"+cfg["token"][:10]+"@localhost")
        with ENV.open("x",encoding="utf8") as fp:
            for k,v in settings.items():
                fp.write(f"{k}={v or ''}\n")
    env = dict(dotenv_values(ENV))
    required={"DB_USER":APP,"SQL_DB_USER":READER,"DB_NAME":SCHEMA,"MYSQL_DATABASE":SCHEMA,
              "SQL_DB_NAME":SCHEMA,"DB_HOST":"127.0.0.1","MYSQL_HOST":"127.0.0.1",
              "PUBLIC_INSTALL_ID":cfg["token"],"CHROMA_DB_PATH":"data/chroma_public",
              **{k:str(v)for k,v in cfg["ports"].items()}}
    if any(env.get(k)!=v for k,v in required.items()):
        raise ValueError("The environment does not belong to this isolated installation")
    return cfg,env


def executable():
    candidates = [shutil.which("mysqld"),os.getenv("FINSIGHT_MYSQLD")]
    std = Path(os.getenv("ProgramFiles","C:/Program Files"))/"MySQL"
    candidates.extend(sorted(std.glob("MySQL Server */bin/mysqld.exe"),reverse=True))
    for p in candidates:
        if p and Path(p).is_file():
            return Path(p).resolve()
    raise RuntimeError("Install MySQL Server 8.4+ or set FINSIGHT_MYSQLD to mysqld.exe")


def connection(cfg):
    import pymysql
    db=pymysql.connect(host="127.0.0.1",port=cfg["ports"]["DB_PORT"],user="root",
                       password=cfg["root"],autocommit=True,connect_timeout=3)
    with db.cursor() as c:
        c.execute("SELECT @@datadir")
        if Path(c.fetchone()[0]).resolve()!=(HOME/"instance").resolve():
            db.close()
            raise RuntimeError("Wrong server instance")
    return db


def server(cfg):
    import pymysql
    port=cfg["ports"]["DB_PORT"]
    with socket.socket() as s:
        s.settimeout(1)
        live=s.connect_ex(("127.0.0.1",port))==0
    if live:
        with connection(cfg):
            return
    binary=executable()
    HOME.mkdir(exist_ok=True)
    directory=HOME/"instance"
    args=[str(binary),"--no-defaults","--basedir="+str(binary.parents[1]),"--datadir="+str(directory),
          "--log-error="+str(HOME/"server.log"),"--mysqlx=OFF"]
    if not directory.exists():
        subprocess.run(args+["--initialize-insecure"],check=True,cwd=HOME)
    if not (directory/"mysql").is_dir():
        raise RuntimeError("Incomplete instance. Check .runtime/public/mysql/server.log")
    # Provision the private admin before the TCP listener becomes ready.
    init=HOME/"bootstrap.sql"
    init.write_text("ALTER USER 'root'@'localhost' IDENTIFIED BY '"+cfg["root"]+"';\n",encoding="ascii")
    try:
        proc=subprocess.Popen(args+["--port="+str(port),"--bind-address=127.0.0.1","--init-file="+str(init),
                      "--secure-file-priv=NULL","--innodb-buffer-pool-size=192M","--skip-log-bin",
                      "--pid-file="+str(HOME/"instance.pid")],cwd=HOME,
                      stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                      creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        for _ in range(90):
            if proc.poll() is not None:
                break
            try:
                with connection(cfg):
                    return
            except pymysql.MySQLError:
                time.sleep(1)
        raise RuntimeError("MySQL failed to start. Check .runtime/public/mysql/server.log")
    finally:
        init.unlink(missing_ok=True)


def provision(cfg,env):
    from sqlalchemy import create_engine,text,select
    from sqlalchemy.engine import URL
    from src.init_db import Base
    from src.agent.v3.repository import metadata, stage_release, releases, facts, reports, pointer
    from src.agent.v3.contracts import Fact
    from src.etl.provenance_store import metadata as provenance
    from src.etl.release_profiles import check_report_coverage
    from experiments.data import assets
    from src.etl.ocr_trial import publish_trial
    from src.etl.real_delivery import create_reader
    with connection(cfg) as conn,conn.cursor()as c:
        c.execute("CREATE DATABASE IF NOT EXISTS finsight_course_v1 CHARACTER SET utf8mb4")
        c.execute("CREATE USER IF NOT EXISTS 'fs_course_app'@'localhost' IDENTIFIED BY %s",(env["DB_PASSWORD"],))
        c.execute("GRANT ALL ON finsight_course_v1.* TO 'fs_course_app'@'localhost'")
    url=URL.create("mysql+pymysql",username=APP,password=env["DB_PASSWORD"],host="127.0.0.1",
                   port=cfg["ports"]["DB_PORT"],database=SCHEMA,query=dict(charset="utf8mb4"))
    engine=create_engine(url)
    for m in (Base.metadata,metadata,provenance):
        m.create_all(engine)
    sql=(ROOT/"backend-java/src/main/resources/db/migration/V2__company_table.sql").read_text("utf8")
    with engine.begin() as c:
        c.execute(text(sql[sql.index("CREATE TABLE"):].split(";")[0]))
    for name in LEVELS:
        ds=load(ROOT/"datasets"/(name+".json"))
        v=ds["version"]
        path=assets(v)
        idx=load(path/"index.json")
        manifest=load(path/"manifest.json")
        rows=load(path/"reports.json")
        check_report_coverage(manifest,rows)
        if not idx["accepted"] or v!=idx["version"] or idx["chunks"]!=manifest["chunk_count"]:
            raise ValueError("Incomplete index")
        with engine.connect()as c:
            old=c.execute(select(releases).where(releases.c.version==v)).mappings().one_or_none()
            if old and old["status"]=="experimental":
                if old["index_collection"]!=idx["collection"]:
                    raise ValueError("Existing installation has a different index mode")
                continue
        manifest["reconstruction"]=idx["restored_passages"]
        objs=[Fact.model_validate(s)for s in load(path/"facts.json")]
        if len(objs)!=ds["facts"]:
            raise ValueError("Missing facts")
        stage_release(engine,v,objs,rows,idx["collection"],manifest)
        publish_trial(engine,v,dict(inventory_checked=True,index_verified=True))
        print(ds["dataset"],len(objs),"rows published",flush=True)
    with engine.begin() as c:
        for stock in {x["stock_code"] for x in rows}:
            subset=[x for x in rows if x["stock_code"]==stock]
            years=[x["year"]for x in subset]
            c.execute(text("INSERT IGNORE INTO company(stock_code,abbr,data_status,dataset_tag,first_year,last_year) VALUES(:code,:abbr,'imported','course',:a,:b)"),
                      dict(code=stock,abbr=subset[0]["company"],a=min(years),b=max(years)))
    engine.dispose()
    # Only this process temporarily assumes the account for grants.
    os.environ.update(DB_USER="root",DB_PASSWORD=cfg["root"])
    try:
        grants=create_reader()
    finally:
        os.environ.update(DB_USER=APP,DB_PASSWORD=env["DB_PASSWORD"])
    print("Read-only grants",len(grants["granted"]))


if __name__=="__main__":
    os.chdir(ROOT)
    cfg,env=config()
    os.environ.update(env)
    if "--config" not in sys.argv:
        if "--stop" in sys.argv:
            with connection(cfg) as db,db.cursor()as c:
                c.execute("SHUTDOWN")
        else:
            server(cfg)
            provision(cfg,env)
