=====================
Environment Variables
=====================

The repository ships ``.env.example``. Run ``./setup-dev.sh`` from the repository
root to create a private ``.env`` with random Django and database secrets.
The legacy ``./first_run.dev.sh`` runs the same setup. Both keep existing files.
To use the local defaults unchanged, run ``cp -n .env.example .env`` first.

Local services
--------------

* Django connects to PostgreSQL at ``db:5432``. Match ``SQL_DATABASE``,
  ``SQL_USER`` and ``SQL_PASSWORD`` to ``POSTGRES_DB``, ``POSTGRES_USER``
  and ``POSTGRES_PASSWORD``. Postgres initializes credentials on first boot.
* For another stack, use a separate checkout for bind mounts. Set a unique
  ``COMPOSE_PROJECT_NAME`` and ``ESIM_DEV_TAG`` and choose unused host ports
  for ``ESIM_HTTP_PORT`` (80), ``ESIM_EDA_PORT`` (3000),
  ``ESIM_ARDUINO_PORT`` (4200) and ``ESIM_DJANGO_PORT`` (8000).
  Shell overrides win. Use ``--port`` to move a running HTTP listener.
  Setup adjusts ``EDA_PUBLIC_URL`` for HTTP. Set it yourself for direct Compose.
* Choose ``./setup-dev.sh --port 8080`` to avoid changing the system's
  privileged port threshold with rootless Podman.

Optional features
-----------------

* Leave ``EMAIL_HOST_USER`` empty for console mail. Find signup codes in
  ``./setup-dev.sh --logs django``. For SMTP set the host, port, TLS mode,
  username, password and ``DEFAULT_FROM_EMAIL``.
* For Google login supply both ``SOCIAL_AUTH_GOOGLE_OAUTH2_*`` values,
  register ``GOOGLE_OAUTH_REDIRECT_URI`` and update ``POST_ACTIVATE_REDIRECT_URL``.
* Set ``GEMINI_API_KEY`` for Gemini or point ``OLLAMA_HOST`` and
  ``OLLAMA_MODEL`` at a running Ollama service.
* Configure the LTI consumer key and shared secret per assignment in the app.

Simulations
-----------

All of these are optional.

* ``SIMULATION_TIME_LIMIT`` (60): seconds one simulation may run. A limit set
  on the admin page wins.
* ``SIMULATION_LEASE_SECONDS`` (30): how long a job may go without a sign of
  life from its worker before another worker takes it over.
* ``SIMULATION_MAX_ATTEMPTS`` (3): how often a job is started before it is
  reported as failed.
* ``SIMULATION_MAX_QUEUED_PER_USER`` (200): waiting jobs one user may have.
  Visitors who are not signed in share this limit per IP address, so keep it
  larger than a class.
* ``SIMULATION_JOB_RETENTION_HOURS`` (24): when finished jobs are deleted.
  Results in the simulation history are kept.

``CELERY_WORKERS`` sets how many simulations run at once in production. One
long run occupies one of them, so use about one per available CPU core.
Simulations use the ``simulation`` queue, everything else the ``celery``
queue. Each queue needs a worker, so update the Compose file and the code
together.

Production
----------

Start with ``cp -n .env.example .env.prod``. Before starting services, set
``DJANGO_DEBUG=False``, replace ``SECRET_KEY`` and database passwords, configure
public URLs and review host settings. Use ``--env-file .env.prod`` with
``docker-compose.prod.yml``. Keep both local files out of version control.
