from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.clean import clean
from pipeline.collect import collect
from pipeline.enrich import enrich
from pipeline.io import load_config
from pipeline.load import load
from pipeline.monitor import notify_failure
from pipeline.report import report
from pipeline.train import train

cfg = load_config()
owners = cfg["owners"]

with DAG(
    "recsys_daily_pipeline",
    schedule=cfg["schedule"],
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=1),
    tags=["practice9", "recsys"],
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=1),
        "retry_exponential_backoff": True,
        "execution_timeout": timedelta(minutes=30),
        "depends_on_past": False,
        "email_on_failure": False,
    },
) as dag:
    t_collect = PythonOperator(task_id="collect", python_callable=collect, owner=owners["collect"])
    t_clean = PythonOperator(task_id="clean", python_callable=clean, owner=owners["clean"])
    t_enrich = PythonOperator(task_id="enrich", python_callable=enrich, owner=owners["enrich"])
    
    t_train = PythonOperator(
        task_id="train", 
        python_callable=train, 
        owner=owners["train"],
    )
    
    t_load = PythonOperator(task_id="load", python_callable=load, owner=owners["load"])
    t_report = PythonOperator(task_id="report", python_callable=report, owner=owners["report"])
    t_notify = PythonOperator(task_id="notify", python_callable=notify_failure, trigger_rule="one_failed",
                              retries=0, owner=owners["notify"])

    t_collect >> t_clean >> t_enrich >> t_train >> t_load >> t_report >> t_notify