# Exposed API / provider credential

- **Detect:** gitleaks CI failure, a provider alert, or unexpected provider usage or spend.
- **Contain:** rotate immediately.
  - Twilio: create a new key and re-save it in Telephony (old secrets are re-encrypted with `TELEPHONY_ENCRYPTION_KEYS` rotation).
  - Stripe, Anthropic, Deepgram, ElevenLabs, Voyage: rotate in the provider console and update `.env`.
  - MFA, telephony or backup keys: add the new key first (comma list), re-encrypt, then remove the old one.
- **Preserve evidence:** commit, location and exposure window; the provider's usage logs.
- **Recover and validate:** confirm the old credential is rejected and run a provider re-test in Telephony.
- **Review:** how it leaked; add a gitleaks rule if needed.
