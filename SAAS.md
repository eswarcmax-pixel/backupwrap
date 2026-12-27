# Premium SaaS design (proposal)

Nothing here is built. Today's code is a single-site, local dashboard.

## Who it is for

Managed service providers and IT teams that run both Veeam and Commvault, or look
after backups for several customers.

## Shape

```
Customer site                              Cloud
Veeam / Commvault <-- collector agent ---> API --> database --> web app
                      (outbound HTTPS only)        alerts, reports, billing
```

- **Collector agent:** today's connectors, run as a service. It sends job states up
  and asks for pending actions. No inbound firewall ports.
- **Vendor passwords stay at the customer site.** The cloud never holds them.
- **Actions** are queued in the cloud, expire after a few minutes, and are checked
  again by the agent. The customer can turn them off at the agent, which the cloud
  cannot override.

## What premium adds

| Feature | Starter | Professional | Enterprise |
|---|---|---|---|
| Unified job dashboard | yes | yes | yes |
| Email alerts | yes | yes | yes |
| History | 7 days | 90 days | 1 year or more |
| Job actions, with named-user audit | | yes | yes |
| Scheduled compliance reports | | yes | yes |
| Teams / chat / ticketing integrations | | yes | yes |
| Single sign-on, custom roles, approvals | | | yes |
| Multi-customer (MSP) view | | | yes |

**Pricing:** charge per protected workload or per connected backup server, billed
monthly or yearly. Set the figures after talking to a few likely buyers.

## Required before the first paying customer

- Test both connectors, including actions, against real servers.
- Named accounts with multi-factor sign-in, replacing the shared action password.
- Strict separation of customer data, tested.
- Signed agent releases and a safe update path.
- Encryption in transit and at rest, privacy policy, terms, support process.
- Check Veeam's and Commvault's API licence and trademark terms.

## Suggested stack

Next.js and Postgres for the web app and API, Stripe for billing, an identity
provider for sign-in and single sign-on, and the Python agent on site.

## Order of work

1. Pilot today's tool with real servers.
2. Sign-up, tenants, agent pairing, read-only cloud dashboard.
3. History, alerts, reports.
4. Named-user actions and audit.
5. Billing and plans.
