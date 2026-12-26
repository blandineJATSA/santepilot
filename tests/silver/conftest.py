"""Session Spark locale, partagée par tous les tests de la couche silver.

Les réglages ci-dessous accélèrent Spark sur de TRÈS petits jeux de données de test.
Ils ne concernent que les tests : en production (Databricks), les réglages par défaut restent.
"""
import os
import sys

import pytest
from pyspark.sql import SparkSession


@pytest.fixture(scope="session")
def spark():
    # Si Spark doit lancer des processus Python, il utilise celui du venv
    os.environ["PYSPARK_PYTHON"] = sys.executable
    session = (SparkSession.builder
               .master("local[1]")
               .appName("tests-silver")
               .config("spark.sql.shuffle.partitions", "1")
               .config("spark.default.parallelism", "1")
               .config("spark.sql.adaptive.enabled", "false")
               .config("spark.sql.codegen.wholeStage", "false")
               .config("spark.ui.enabled", "false")
               .getOrCreate())
    yield session
    session.stop()