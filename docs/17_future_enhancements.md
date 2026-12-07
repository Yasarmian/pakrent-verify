# 31–32. Future enhancements and limitations

## Known limitations (honest list)
1. **No official integrations.** NADRA identity checks and police registration are mock/manual. The NADRA provider is disabled and raises an error if selected.
2. **Legal effect not established.** Electronic consent may not satisfy KP Act s.3 notarisation or ETO s.31(1)(e); see the legal matrix.
3. **Stamp duty and Sub-Registrar registration** are not handled; the form only warns for terms over one year.
4. **SMS** has only console (demo) and disabled providers; a real gateway contract is needed.
5. **Urdu translation is partial** (356 of 1,085 strings) and machine-assisted; needs native review. PDFs are fully bilingual for agreement content.
6. **Demonstration jurisdictions**: Abbottabad stations and area mappings are illustrative.
7. **Performance** measured only on one 4-vCPU machine with the load generator on the same host (PERFORMANCE.md); no capacity claim for production.
8. **Malware scanning** defaults to a heuristic scanner; ClamAV must be configured for production.
9. **Accessibility** has not been audited with assistive technology.
10. **Background jobs** run as a daily cron, not a task queue; e-mail is sent synchronously.

## Roadmap

| Phase | Enhancement |
|---|---|
| Pilot readiness | Legal opinion; MoU with Abbottabad police; SMS gateway; ClamAV; verified station data; penetration test; Urdu review; accessibility audit |
| Integrations | Authorised NADRA Verisys provider (implement `AuthorizedNadraVerificationProvider`); official police API provider; e-stamp paper reference validation; e-notarisation if legally enabled |
| Signatures | ETO-compliant advanced electronic signatures via a certification service provider (provider interface already exists) |
| Mobile | Flutter apps (guide: 18_mobile_integration.md), push notifications, offline drafts |
| Operations | Celery/RQ task queue for e-mail/SMS; Sentry; Prometheus metrics; read replicas |
| Expansion | Other KP districts, then other provinces (Punjab Temporary Residents rules, Sindh, ICT) via policies/templates |
| Analytics | Anonymised rental-market statistics for district administrations |
| Payments | Integration with bank/IBFT/Raast for rent receipts (records only today) |
