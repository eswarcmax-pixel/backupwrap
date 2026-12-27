# Deployment

Local Docker Desktop only. Put `POSTGRES_PASSWORD` in `.env`, then:

```powershell
docker compose --profile agent up -d --build
```

`--profile agent` adds the two simulators and a demo agent. Migrations run at startup.
A production deployment (public HTTPS, backups, monitoring, upgrades) has not been designed.
For an agent at a real site see README.md.
