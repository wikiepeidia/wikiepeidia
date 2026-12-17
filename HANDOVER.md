yeah shit idk man i am cooking maybe i handover to gemini
Good time to hand over, nothing is half-done. Your local copy already has the changes from both #35 and #36, and only your own TODO.MD edits were uncommitted when I last looked. Your limit resets in about 2 days, so you could also just wait.

Gemini CLI reads GEMINI.md by default, not AGENTS.md, so paste this first:

Read AGENTS.md first and follow it: commit credits (chuchoagaran goes first on
anything using the infinite numbers), PR rules, mock renders, which branches
never to delete.

Repo: my GitHub profile README cards plus the rank page in site/.

- .github/scripts/profile_activity.py: rank card, quests, streak
- .github/scripts/pet.py and pet-stages.json: the pet (92 stages)
- .github/scripts/infinite_number.py: giant number names, keep them
- site/: the rank page. It runs the same Python scripts, and every visible
  text needs a translation in site/translations.json

Rules:

- While working, test only what you touch: python tests/fast.py pet
- Run python tests/fast.py (about 2 minutes) once, before opening a PR
- Work on a branch and open a PR. Never merge it, I do that
- Never commit TODO.MD and never read or commit secrets
- Rank card: no "+999" or "beats" lines. Only S star keeps 999 Femtillion

Task:
If you want the pet decay, put this after Task:

In pet.py, a starving pet (no feed for over 72 hours) earns half XP from the
owner's activity and from "pet: play" until someone feeds it. "pet: feed"
always pays in full. Never take away XP or levels. A pet that was never fed is
not starving. Say "half XP" in the play reply and on the card, and add tests.
Have Gemini do one small task per PR, and check the before/after pictures before you merge. When your limit is back, I can review what it did.

Go feed your pet, it costs 0% 🍖
