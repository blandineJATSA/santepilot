"""Outils communs aux tests de la couche silver.

`creer_df` fabrique un petit DataFrame à partir de lignes Python, en générant une requête
SQL `VALUES` exécutée entièrement par Spark (Java). Contrairement à `spark.createDataFrame`,
aucun processus Python auxiliaire n'est lancé : sous Windows, ces processus sont lents
et peuvent dépasser le délai de connexion de Spark (« Python worker failed to connect back »).
"""
import re
from datetime import date, datetime
from decimal import Decimal

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F


def _litteral(valeur) -> str:
    """Traduit une valeur Python en littéral SQL Spark."""
    if valeur is None:
        return "NULL"
    if isinstance(valeur, bool):              # avant int : en Python, bool est un int
        return "TRUE" if valeur else "FALSE"
    if isinstance(valeur, datetime):          # avant date : datetime est une date
        return f"TIMESTAMP '{valeur:%Y-%m-%d %H:%M:%S}'"
    if isinstance(valeur, date):
        return f"DATE '{valeur:%Y-%m-%d}'"
    if isinstance(valeur, (int, float, Decimal)):
        return str(valeur)
    return "'" + str(valeur).replace("'", "''") + "'"


def creer_df(spark, lignes: list[tuple], schema: str) -> DataFrame:
    """Crée un DataFrame à partir de lignes et d'un schéma « nom type, nom type, … ».

    Exemple : creer_df(spark, [("a", 1)], "cas string, valeur int")
    """
    # On découpe sur les virgules qui ne sont pas dans des parenthèses (decimal(12,2))
    colonnes = [morceau.strip().split(maxsplit=1) for morceau in re.split(r",(?![^()]*\))", schema)]
    alias = ", ".join(f"col{i + 1}" for i in range(len(colonnes)))
    projection = ", ".join(f"CAST(col{i + 1} AS {type_}) AS {nom}" for i, (nom, type_) in enumerate(colonnes))
    valeurs = ", ".join("(" + ", ".join(_litteral(v) for v in ligne) + ")" for ligne in lignes)
    return spark.sql(f"SELECT {projection} FROM VALUES {valeurs} AS t({alias})")


def ecarts(lignes: DataFrame, regle: Column) -> list[tuple]:
    """Applique une règle et renvoie les cas dont le résultat diffère de la colonne `attendu`.

    Une liste vide signifie que tous les cas sont conformes. Une condition nulle compte
    comme non enfreinte, comme dans `premiere_regle_enfreinte`.
    """
    resultat = lignes.select("cas", "attendu", F.coalesce(regle, F.lit(False)).alias("obtenu"))
    return [(r["cas"], r["attendu"], r["obtenu"]) for r in resultat.collect() if r["attendu"] != r["obtenu"]]