"""Ligne de commande `indusense`. C'est le seul endroit où les composants sont assemblés.

    uv run indusense bronze validate
    uv run indusense db migrate
    uv run indusense bronze load [--only telemetry] [--force]
"""

import typer

from indusense.settings import PROJECT_ROOT

app = typer.Typer(help="InduSense : ingestion des données de maintenance prédictive.", no_args_is_help=True)
bronze_app = typer.Typer(help="Couche bronze.", no_args_is_help=True)
db_app = typer.Typer(help="Base de données (migrations Alembic).", no_args_is_help=True)
app.add_typer(bronze_app, name="bronze")
app.add_typer(db_app, name="db")


def composeIngestor(contracts, engine=None):
    """Assemble l'écriture en base et l'ingestion pour des contrats validés."""
    from sqlalchemy import create_engine

    from indusense.bronze_writer import BronzeWriter
    from indusense.ingest import BronzeIngestor
    from indusense.settings import Settings, hashSaltFromEnv

    engine = engine or create_engine(Settings.fromEnv().url)
    return BronzeIngestor(BronzeWriter(engine, contracts), hashSaltFromEnv())


def composeArtifacts(ingestor, output_dir=None):
    """Artefacts d'un lot, calculés avec la même connexion que l'ingestion."""
    from indusense.artifacts import ARTIFACTS_DIR, BronzeArtifacts

    writer = ingestor.writer
    return BronzeArtifacts(writer.engine, writer, output_dir or ARTIFACTS_DIR)


def _selected(contracts, only):
    return [c for c in contracts if not only or c.document["target"]["table"] in only]


def _validate():
    from indusense.validation import ContractValidator

    result = ContractValidator().validate()
    for issue in result.issues:
        typer.secho(str(issue), fg=typer.colors.RED, err=True)
    return result


@bronze_app.command("validate")
def validate() -> None:
    """Valide les contrats et les confronte aux fichiers réels (règles 1 à 11). Code 1 au moindre problème."""
    result = _validate()
    if not result.ok:
        raise typer.Exit(1)
    for contract in result.contracts:
        typer.echo(f"OK  {contract.file} -> {contract.table}")


@bronze_app.command("load")
def load(only: list[str] = typer.Option(None, "--only", help="tables à charger (ex. telemetry)"),
         force: bool = typer.Option(False, "--force", help="recharger même si le lot est déjà scellé")) -> None:
    """Valide puis charge les sources dans le bronze. Rien n'est chargé si un contrat est invalide."""
    result = _validate()
    if not result.ok:
        typer.secho("contrats invalides : rien n'est chargé", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    contracts = _selected(result.contracts, only)
    ingestor = composeIngestor(result.contracts)
    artifacts = composeArtifacts(ingestor)
    failed = False
    for contract in contracts:
        try:
            outcome = ingestor.run(contract, force=force)
        except Exception as error:  # le lot est tracé FAILED dans le registre
            typer.secho(f"FAILED   {contract.table} : {error}", fg=typer.colors.RED, err=True)
            failed = True
            continue
        batch = outcome.batch
        typer.echo(f"{batch.status:<8} {batch.target_table} : {batch.records_read} lues, "
                   f"{batch.records_inserted} insérées, {batch.records_with_cast_errors} en erreur de conversion")
        if batch.status == "SUCCESS":
            folder = next(iter(artifacts.write(contract, batch).values())).parent
            typer.echo(f"         artefacts : {folder.relative_to(PROJECT_ROOT).as_posix()}")
    if failed:
        raise typer.Exit(1)


@bronze_app.command("report")
def report(only: list[str] = typer.Option(None, "--only", help="tables concernées (ex. telemetry)")) -> None:
    """Régénère les artefacts du dernier lot SUCCESS de chaque table, sans rien charger."""
    from indusense.validation import ContractValidator

    result = ContractValidator().validate(check_sources=False)
    artifacts = composeArtifacts(composeIngestor(result.contracts))
    for contract in _selected(result.contracts, only):
        batch = artifacts.latestSuccess(contract)
        if batch is None:
            typer.echo(f"—        {contract.table} : aucun lot SUCCESS")
            continue
        folder = next(iter(artifacts.write(contract, batch).values())).parent
        typer.echo(f"OK       {contract.table} : {folder.relative_to(PROJECT_ROOT).as_posix()}")


@db_app.command("migrate")
def migrate(revision: str = typer.Argument("head")) -> None:
    """Applique les migrations Alembic (relues au préalable)."""
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), revision)
