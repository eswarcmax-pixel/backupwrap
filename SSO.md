# Single sign-on (OpenID Connect)

Set on the server, by its operator, in `.env`; organizations cannot configure it.

```
BACKUPWRAP_OIDC_ISSUER=https://login.example.com/tenant/v2.0
BACKUPWRAP_OIDC_CLIENT_ID=...
BACKUPWRAP_OIDC_CLIENT_SECRET=...
BACKUPWRAP_OIDC_NAME=Company account
```

Register the redirect address `<APP_URL>/api/auth/sso/callback` with the provider. Optional:
`BACKUPWRAP_OIDC_CA_FILE` (private certificate authority) and `BACKUPWRAP_OIDC_TRUST_EMAIL=true` for a provider that
never sends `email_verified` (Entra ID does not); set it only if users cannot choose their own email address there.

- Authorization code flow with PKCE, state and nonce; RS256 ID tokens checked for signature, issuer, audience and time.
- **Only existing accounts** can sign in, matched by email. Nothing is created and no role is granted.
- An account with two-factor turned on is still asked for its code unless the provider reports `amr: mfa`.
- Password sign-in stays available. Confirming your password for sensitive changes still uses the local password or code.

Tested with a made-up provider only (`backend/tests/oidc_test.py`), **not with Entra ID, Okta, Keycloak or ADFS**.
SAML is not built. Signing out does not sign out of the provider, and disabling someone there does not end their
BackupWrap session.
