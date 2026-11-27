"""Environnement Alembic.

- `target_metadata` est dérivée des contrats `config/bronze/*.yml`. Seules les
  règles portant sur les contrats sont vérifiées : les fichiers de données ne
  sont pas nécessaires pour générer une migration. Un contrat invalide arrête tout.
- Seul le schéma `bronze` est géré : les autres schémas ne sont jamais proposés
  à la suppression.
- L'URL vient de `.env` (`indusense.settings`), ou d'une connexion fournie par
  l'appelant (tests) via `config.attributes["connection"]`.
"""

from alembic import context
from sqlalchemy import create_engine

from indusense.bronze_tables import BRONZE_SCHEMA, buildMetadata
from indusense.settings import Settings
from indusense.validation import ContractValidator

config = context.config

_result = ContractValidator().validate(check_sources=False)
if not _result.ok:
    raise SystemExit("contrats invalides, migration impossible :\n" + "\n".join(map(str, _result.issues)))
target_metadata = buildMetadata(_result.contracts)


def include_name(name, type_, parent_names):
    if type_ == "schema":
        return name == BRONZE_SCHEMA
    return True


def _configure(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        compare_type=True,
        compare_server_default=True,
    )


def run_migrations_offline() -> None:
    context.configure(
        url=Settings.fromEnv().url, target_metadata=target_metadata,
        literal_binds=True, include_schemas=True, include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(Settings.fromEnv().url)
    with engine.connect() as conn:
        _configure(conn)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
