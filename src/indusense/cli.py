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


# -- silver -----------------------------------------------------------------------------

silver_app = typer.Typer(help="Couche silver.", no_args_is_help=True)
app.add_typer(silver_app, name="silver")


def _silverConfig():
    from indusense.silver_config import SilverConfig

    config, issues = SilverConfig.load()
    for issue in issues:
        typer.secho(str(issue), fg=typer.colors.RED, err=True)
    if issues:
        raise typer.Exit(1)
    return config


def composeSilver(engine=None):
    """Assemble le générateur et les artefacts silver (contrats bronze validés + configuration silver)."""
    from sqlalchemy import create_engine

    from indusense.settings import Settings
    from indusense.silver_artifacts import SilverArtifacts
    from indusense.silver_generator import SilverGenerator
    from indusense.validation import ContractValidator

    result = ContractValidator().validate(check_sources=False)
    if not result.ok:
        for issue in result.issues:
            typer.secho(str(issue), fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    config = _silverConfig()
    engine = engine or create_engine(Settings.fromEnv().url)
    return SilverGenerator(engine, result.contracts, config), SilverArtifacts(engine, result.contracts, config)


@silver_app.command("validate")
def silverValidate() -> None:
    """Valide config/silver/silver.yml (forme, cohérence avec les contrats bronze). Code 1 au moindre problème."""
    config = _silverConfig()
    for name, spec in config.document["tables"].items():
        typer.echo(f"OK  {spec['source']} -> {spec['target']}")


@silver_app.command("build")
def silverBuild() -> None:
    """Reconstruit le silver depuis le bronze (le bronze n'est que lu), puis écrit les artefacts."""
    generator, artifacts = composeSilver()
    outcome = generator.build()
    for table in outcome.tables.values():
        typer.echo(f"{outcome.status:<8} {table.table} : {table.rows_read} lues, {table.rows_written} écrites, "
                   f"{table.rows_discarded} copies écartées, {table.rows_quarantined} en quarantaine, "
                   f"{table.values_imputed} valeurs estimées, {table.rows_filled} heures créées")
    folder = next(iter(artifacts.write().values())).parent
    typer.echo(f"         artefacts : {folder.relative_to(PROJECT_ROOT).as_posix()}")


@silver_app.command("report")
def silverReport() -> None:
    """Régénère les artefacts de la dernière exécution silver réussie, sans rien reconstruire."""
    _, artifacts = composeSilver()
    folder = next(iter(artifacts.write().values())).parent
    typer.echo(f"OK  artefacts : {folder.relative_to(PROJECT_ROOT).as_posix()}")
