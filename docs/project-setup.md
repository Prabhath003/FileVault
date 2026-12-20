# Project setup playbook

A checklist for starting any new repository the way FileVault is set up. Most items are one
setting or one command, and none of them need a paid service.

## Repository settings

| Setting | Where | Why |
|---|---|---|
| **Automatically delete head branches** | Settings → General → Pull Requests | Merged branches disappear on their own, so the next change always starts from a clean `main`. |
| Squash merging only (optional) | Same page: untick *merge commits* and *rebase* | One commit per PR, readable history. |
| Branch protection / ruleset on `main` | Settings → Rules → Rulesets | Require pull requests and the aggregate **CI passed** check; block force-pushes and deletion. Set the target to the default branch (an empty target protects nothing). |
| Pages source = **GitHub Actions** | Settings → Pages | The site is deployed by a workflow from `main`; no `gh-pages` branch. |
| Private vulnerability reporting | Settings → Advanced Security | Gives `SECURITY.md` a real reporting channel. |
| Actions enabled | Settings → Actions | CI, docs and release workflows. |

## Auto-delete merged branches

The setting deletes a pull request's branch right after it is merged (only branches that live in
the same repository; protected branches are never deleted). A deleted branch can be restored from
the pull request page, so it is safe to turn on.

In the browser: **Settings → General → Pull Requests → Automatically delete head branches**.

With the GitHub CLI, for one repository:

```bash
gh api -X PATCH repos/OWNER/REPO -F delete_branch_on_merge=true
```

For every repository you own:

```bash
gh repo list OWNER --limit 200 --json name --jq '.[].name' |
  xargs -I{} gh api -X PATCH repos/OWNER/{} -F delete_branch_on_merge=true
```

Verify it:

```bash
gh api repos/OWNER/REPO --jq .delete_branch_on_merge   # true
```

Branches that existed before you turned it on are not removed. List and delete the stale ones:

```bash
gh api repos/OWNER/REPO/branches --jq '.[].name'
gh api -X DELETE repos/OWNER/REPO/git/refs/heads/BRANCH_NAME
```

!!! note "Why this matters in practice"
    Without it, a merged branch can linger. Pushing a new squash-based change to the same name is
    then rejected as non-fast-forward, and a pull request opened from it shows the old, already
    merged commits.

## Repository files

- `CLAUDE.md` with the project's conventions and the commands to run before pushing.
- `.github/`: CI workflow with a single aggregate **CI passed** job, PR and issue templates,
  `CODEOWNERS`, Dependabot for every ecosystem the repo actually uses.
- `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md` (Keep a Changelog), a `docs/` site.
- Reproducible builds: a lockfile, hash-pinned install in the Docker image, CI checks that the
  lockfile is current.

## Browser-only demo

Every web project gets a free, always-on demo on GitHub Pages, built from `main`. The recipe is a
reusable skill: [`browser-demo`](https://github.com/Prabhath003/FileVault/blob/main/.claude/skills/browser-demo/SKILL.md).
FileVault's own write-up is [Browser-only demo](browser-demo.md).

### Use the skill in other projects

Copy the skill folder once and every project can use it:

```bash
mkdir -p ~/.claude/skills/browser-demo
curl -fsSL https://raw.githubusercontent.com/Prabhath003/FileVault/main/.claude/skills/browser-demo/SKILL.md \
  -o ~/.claude/skills/browser-demo/SKILL.md
```

To share it with a team instead, commit it to that project as `.claude/skills/browser-demo/SKILL.md`.
Also add this line to your personal Claude instructions so it applies to new projects:

> Every project gets a browser-only GitHub Pages demo built from `main` (no separate branch).
