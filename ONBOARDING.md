# Connecting backup servers

There are two ways to connect.

## Direct (default)

Connected Servers → **Add Server**: vendor, address, sign-in, **Run checks**, review, save. The server reads
the backup server itself and stores the credential encrypted ([SECURITY.md](SECURITY.md)). It needs
`BACKUPWRAP_CREDENTIAL_KEY` ([DEPLOYMENT.md](DEPLOYMENT.md)). Before a real server, follow
[REAL-SERVER-VALIDATION.md](REAL-SERVER-VALIDATION.md).

## Remote collector (isolated sites)

A connection is an address saved in BackupWrap and a credential saved on a collector (the site agent).
BackupWrap never receives that credential. The rest of this page is about this way.

Everything here has been tested against BackupWrap's simulators only. **No real Veeam or Commvault server
has been connected.** Do the first connection with a read-only account, on a non-production server if you
have one.

## Before you start

1. A computer at the site that reaches the backup server over HTTPS and reaches BackupWrap. It only makes
   outbound connections.
2. A paired agent (Site Agents → Add an agent), running as a dedicated operating-system account:

       python -m backupwrap.agent pair --url https://backupwrap.example --code CODE
       python -m backupwrap.agent run

   A `config.json` is no longer needed when connections are added in the app. Add `--actions` only if this
   site should be allowed to start, stop and retry jobs.
3. If the backup server's certificate is signed by your own authority (the default on Veeam is self-signed),
   export that certificate as a PEM file to the agent computer.

## First Veeam server

1. In the Veeam console create a dedicated account and give it the **Veeam Backup Viewer** role. Job actions
   need a role that allows them; check it in Veeam's documentation before granting it. (Or register an
   application and give it Backup Viewer.)
2. Allow TCP 9419 from the agent computer to the backup server.
3. BackupWrap → Connected Servers → Add backup server: Veeam, a name, the host name **as written in the
   certificate**, port 9419, the agent, User account or Registered application, **Monitor only**, certificate
   check on. Save.
4. Open the connection, tab Credential, and run the command shown on the agent computer:

       python -m backupwrap.agent credential set CONNECTION_ID --ca-file C:\backupwrap\veeam-ca.pem

5. Press **Test connection**. All seven checks should pass. The API revision is detected (1.3-rev3 to rev0).
6. Compare the jobs, repositories and proxies listed with the Veeam console before relying on them.

## First Commvault server

1. In Command Center create a user with view permission on the servers it should see.
2. Choose the sign-in:
   * **Access token**: signed in as that user, click the user name → Profile → Access tokens → Add token.
     Limit the scope and, under IP allowlist, the agent's address. Copy both tokens; they are shown once.
   * **User account**: the agent signs in with `POST /Login` and the password.
3. Add the connection: Commvault, the Web Server or Command Center host, its HTTPS port (usually 443), the
   API entry point (`/commandcenter/api` or `/webconsole/api`, depending on your installation), the agent,
   **Monitor only**. Save.
4. On the agent computer run `credential set CONNECTION_ID` (with `--ca-file` if needed).
5. Press **Test connection**, then compare the jobs with Command Center.

## Moving a server from config.json

Connected Servers → **Manage here** on the server marked "set in the agent's config file". Enter the address
again and the credential on the agent. The file keeps being used until the credential exists, and history is
kept. Afterwards remove that vendor from `config.json` and its password from the environment.

## Rotating, pausing, disconnecting

* Rotate: run `credential set` again with the new secret.
* Pause: stops reading; the last data stays and is shown as paused.
* Disconnect: removes BackupWrap's copy of that server's jobs, runs and inventory. Nothing is sent to the
  backup server. Then run `credential remove CONNECTION_ID` on the agent.

## How secrets are protected

* Stored in `credentials.json` next to the agent's state file (`--credentials` to move it), mode 0600. On
  Windows the secrets are also encrypted with DPAPI for the agent's account. On Linux the file permissions
  are the only protection; use disk encryption and a dedicated account.
* Each credential is bound to one host, port, path and sign-in method. If any of them is changed in the app,
  or certificate checking is turned off, the agent stops using it until it is entered again on the agent.
* The agent refuses loopback, link-local (cloud metadata) and multicast destinations.
* The certificate is verified unless both the app and the agent (`--allow-insecure-tls`) say otherwise.
* Monitor-only connections refuse, inside the agent, every request except reads and signing in.

## Health states

Connected · Offline · Authentication failed · Permission restricted · TLS validation failed · Unsupported
API version · Synchronization failed · Degraded · Needs credentials · Waiting for first sync · Paused.

## Unconfirmed against a real server

* Veeam: every call was written from the 1.3 reference and run against a simulator.
* Commvault access tokens: the renewal request is documented, but **the field names of its reply are not**.
  BackupWrap assumes `accessToken` and `refreshToken`. If they differ, renewal fails with "create a new
  access token". Commvault states that reusing an old token pair invalidates the whole chain.
* Commvault: the API version is not detected, and `GET /Job` is marked deprecated by the vendor.
* Commvault API entry point and permissions differ between installations.

Sources: [Veeam REST reference](https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/SectionOverview),
[Commvault access tokens](https://documentation.commvault.com/11.44/commcell-console/creating_access_token_02.html),
[token renewal](https://documentation.commvault.com/11.42/software/using_refresh_tokens_to_renew_access_tokens.html),
[Login](https://documentation.commvault.com/v11/software/rest_api_authentication_post_login.html).
