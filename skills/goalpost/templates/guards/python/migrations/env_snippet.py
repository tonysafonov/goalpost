"""What the app's `migrations/env.py` needs so pytest-alembic can drive it. Production path unchanged.

pytest-alembic passes its engine in `config.attributes["connection"]`. For an async app that is the
**AsyncEngine itself**, not a Connection: calling `context.configure(connection=engine)` fails with
"'AsyncEngine' object has no attribute 'get_transaction'". `fileConfig` would also reset the test
process's logging, so skip it when a connection is injected.
"""

# --- near the top, replacing the unconditional fileConfig(...) ---
injected_connection = config.attributes.get("connection")
if config.config_file_name is not None and injected_connection is None:
    fileConfig(config.config_file_name)


# --- in do_run_migrations(connection) ---
def do_run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=config.attributes.get("include_object"),  # tests leave out their own models
    )
    with context.begin_transaction():
        context.run_migrations()


# --- async apps: let run_async_migrations take an engine ---
async def run_async_migrations(connectable=None):
    connectable = connectable or async_engine_from_config(
        config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


# --- the dispatch at the bottom ---
if isinstance(injected_connection, AsyncEngine):
    asyncio.run(run_async_migrations(injected_connection))
elif injected_connection is not None:
    do_run_migrations(injected_connection)  # sync apps: pytest-alembic passed a Connection
elif context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
