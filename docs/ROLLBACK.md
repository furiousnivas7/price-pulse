# ROLLBACK — safe git recipes

Rule: commit a working state **before** every AI task, so there is always something to return to.

```bash
# See what changed
git status && git diff

# Discard unstaged edits to ONE file
git restore path/to/file

# Unstage a file (keep edits)
git restore --staged path/to/file

# Throw away ALL uncommitted work (destructive; check git status first)
git restore . && git clean -nd     # -n = dry run; then `git clean -fd` only if sure

# Undo the last commit but keep the changes
git reset --soft HEAD~1

# Undo a commit that is already pushed (safe, adds a new commit)
git revert <commit-hash>

# Recover something "lost"
git reflog                         # find the hash, then:
git checkout <hash> -- path/to/file

# Experiment safely
git switch -c experiment/<name>    # abandon with: git switch main && git branch -D experiment/<name>

# Mark known-good points
git tag phase-02-done
```

Never `push --force` to `main`. The SQLite DB is not in git, so back up `data/*.db` before schema changes (`cp data/price_pulse.db data/price_pulse.db.bak`).
