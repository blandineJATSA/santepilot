"""Session Spark locale, partagée par tous les tests de la couche silver."""
import os
import sys

import pytest
from pyspark.sql import SparkSession


@pytest.fixture(scope="session")
def spark():
    # Spark lance des processus Python : on lui indique celui du venv
    os.environ["PYSPARK_PYTHON"] = sys.executable
    session = (SparkSession.builder
               .master("local[2]")
               .appName("tests-silver")
               .config("spark.sql.shuffle.partitions", "2")
               .config("spark.ui.enabled", "false")
               .getOrCreate())
    yield session
    session.stop()