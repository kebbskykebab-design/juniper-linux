# Governance

Josef (@kebbskykebab-design) is owner and principal maintainer. The second
active developer is @spopslop1-debug, with ordinary Write access after accepting
the invitation. Both developers may own subsystems, work independently on agreed
tasks, propose architecture changes and review pull requests. Decisions should be discussed
openly and recorded; Josef has final approval of main and release decisions.

Every change goes through PR review and applicable CI. A PR by another
developer or volunteer requires Josef's explicit approval; no contributor
or agent may merge it without that approval. For Josef-authored PRs, his
authorship is his authorization, and the other developer must independently
review. New reviewable commits invalidate approvals. Resolve review threads.

Two active repository rulesets layer independent PR review without bypass
over a restriction that permits only Josef to merge by pull request. This is
not an assertion that CI or CODEOWNERS is fully configured before the
bootstrap PR and second developer are in place. Owner-level access can still
edit repository settings; contributor or bot bypass is prohibited.

Volunteers should use forks; do not grant them unnecessary Write or admin
access. Both named code owners must have accepted Write access before relying
on CODEOWNERS. An invitation alone does not grant access or count as review.
Code-owner review alone is not a conditional owner-identity guarantee; Josef
must explicitly approve every PR he did not author before his final merge.
Only Josef may merge. Required CI must be verified on the exact head before
merging. Do not remove safeguards to accelerate onboarding.
Disputes should be discussed by both developers; unresolved architecture
or release decisions remain unmerged until Josef decides.
