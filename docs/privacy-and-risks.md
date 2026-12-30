# Privacy and risks

## Privacy model
- The app asks for no access to messages, contacts, files, location, camera, microphone or phone calls. All of these are simulated.
- First store version: no network use, no analytics, no purchases and no store SDK. CI checks the permissions of each finished APK. The points below on analytics and purchases are for later versions.
- Saved games stay on the phone. If the local profile is built ([ADR 0003](adr/0003-local-profile-and-scores.md)), its random player id, optional nickname and scores also stay there, are never sent, and can be deleted by the player.
- Expected Android permissions for later versions: internet, and the store's billing permission. Nothing else without a recorded decision.
- No account. A random install id, resettable in settings, is the only identifier.
- Analytics events: first launch, onboarding done, case start and end, chapter reached, hint used, offer seen, purchase result, crash. No free text and no device identifiers.
- Analytics is queued offline, can be switched off, and is off in development. The provider is chosen in Phase 3; it must be reachable from Iran.
- Purchase tokens go only to the verification function and are never logged.

## Risks
| Risk | Effect | Response |
|---|---|---|
| The repository is public | Free-case solution, story and code can be read or copied | Accepted by the Product Owner for case 1 ([ADR 0002](adr/0002-public-repository.md)). All later cases are private from the first commit |
| Store terms, commission and age-rating duties not confirmed | Could change price, timing or content | The stores' own pages could not be read from the development environment. Confirm from the developer panels before Phase 3 |
| Bazaar's Flutter package is ageing | Billing work grows | Proof in the first Phase 1 task; own adapter as fallback |
| Paid content copied from a phone | Lost sales | Signed entitlements and packages; accept that no offline game is copy-proof |
| Persian reads as machine-written | Players leave | Human readthrough before case 1 is final |
| Cases take longer to write than expected | Slow revenue | Measure the cost of case 2 before promising five |
| Title already in use | Rebranding | Store and trademark check before branding is final |
| Low-end phones | Bad reviews | Measured limits in ADR 0001 |
