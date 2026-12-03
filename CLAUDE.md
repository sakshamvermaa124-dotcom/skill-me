# CLAUDE.md

## Log every major change in `interview-prep/`

`interview-prep/` holds the owner's private interview notes about SkillMe. It is gitignored, so these notes are never committed or deployed.

**After any major change, and in the same session, add an entry to `interview-prep/`.** Don't wait to be asked.

### What counts as a major change

- A new feature or a new flow (payments, emails, auth, certificates, admin tools)
- A production bug, an outage or a security fix
- A performance or cost optimisation, including database indexes and query changes
- A database migration or schema change
- A hosting, infrastructure or deploy change (Vercel, Render, Turso, Brevo, DNS)
- A big refactor, or removing a feature

Copy edits, styling tweaks, version bumps and small one-line fixes don't count.

### Where to write it

| Kind of change | File |
|---|---|
| Bug, outage, security issue, slowness, cost | `BOTTLENECK_QUESTIONS.md`: next `B<n>` number, under "Solved" or "Open" |
| Architecture, scaling, a new service or flow | `SYSTEM_DESIGN_QUESTIONS.md` |
| A concept behind the stack (indexes, async, webhooks, migrations) | `TECHNICAL_QUESTIONS.md` |
| Something worth coding from scratch in an interview | `CODING_QUESTIONS.md` |
| A milestone in the project's story | one or two lines in `JOURNEY.md` |

If a change fits more than one file, write the full entry in one file and add a one-line pointer in the others. Read the target file first and follow its existing format.

### What each entry must contain

1. **What happened.** The problem in one or two plain sentences.
2. **How it was found.** What was measured or read, with the real numbers (row counts, timings, user counts, test counts).
3. **Why it happened.** The root cause.
4. **What was changed.** The fix, naming the files.
5. **How we know it works.** Tests, checks, before and after numbers.
6. **What's still open** and **what I'd do at 10× scale.**
7. **3 to 6 questions an interviewer is likely to ask, each with an answer.**

### How to write it

- **Simple language.** Write as if explaining to a smart friend who isn't a developer. Short sentences. Explain every technical word the first time it appears, e.g. "an index (a sorted lookup list, like the index at the back of a book)".
- **First person**, so the owner can say it out loud: "I found…", "I changed…".
- **Real numbers only.** Take them from the code, the tests or production. Never invent them. If a number is an estimate, say so.
- **Honest.** Include wrong guesses that measuring corrected, and anything left unfinished. Interviewers trust a candidate who knows the limits of their own work.
- Each answer should be 2 to 4 sentences, as it would be said in an interview, not an essay.
- Date every entry (e.g. "2 Dec").

When done, tell the user which file and entry you wrote.
