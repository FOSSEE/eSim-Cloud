=========================
DB Switching Instructions
=========================

* To switch between databases, follow the instructions below
* Please note all data in the database will be lost
* Turn off existing containers ``docker-compose -f docker-compose.dev.yml down``
* Create missing settings with ``cp -n .env.example .env`` and edit the database settings. Configure production separately in ``.env.prod`` from the same template.
* Uncomment the appropriate DB Block inside docker-compse.(dev/prod).yml, please note only one db block should be present
* Build Containers and run db migrations again ``./first_run.dev.sh``