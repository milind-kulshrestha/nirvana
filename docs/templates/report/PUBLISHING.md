# Publishing a report to gh-pages

The delivery channel is the `gh-pages` branch of `milind-kulshrestha/nirvana`
(public repo → Pages URLs are public). Every report gets a stable URL:

```
https://milind-kulshrestha.github.io/nirvana/<report>.html
```

`<report>` is a slug you choose, e.g. `factory-200-design`, `factory-200-status`,
`factory-200-ship`. Reuse the same slug to overwrite a report in place (a status
report you refresh mid-drain keeps one URL).

There is no publisher script — it's a few git commands. Run them from a
throwaway worktree of `gh-pages` so you never disturb your feature checkout.

## Flow

```bash
# 1. Check out gh-pages in a throwaway worktree.
#    Use the MAIN checkout for this (gh-pages publishing is the one allowed
#    exception to "don't touch main") or any dir outside your feature worktree.
git worktree add /tmp/nirvana-pages gh-pages

# 2. Copy your rendered HTML in under its slug.
cp <report>.html /tmp/nirvana-pages/<report>.html

# 3. Update index.html to list the report (see "index.html" below).
#    Edit /tmp/nirvana-pages/index.html — add or update the <li> for this slug.

# 4. Commit and push.
git -C /tmp/nirvana-pages add <report>.html index.html
git -C /tmp/nirvana-pages commit -m "publish <report> report"
git -C /tmp/nirvana-pages push origin gh-pages

# 5. VERIFY reachability before you claim it's live. GitHub Pages deploys lag
#    1-5 min after a push, so retry before concluding failure.
for i in 1 2 3 4 5; do
  code=$(curl -s -o /dev/null -w '%{http_code}' \
    https://milind-kulshrestha.github.io/nirvana/<report>.html)
  [ "$code" = "200" ] && { echo "live"; break; }
  echo "attempt $i: HTTP $code — waiting"; sleep 60
done

# 6. Clean up the worktree.
git worktree remove /tmp/nirvana-pages
```

If step 5 never returns `200`, the report is **not published** — report the
failure to the user with the last HTTP code. Never claim a URL is live without a
`200`.

> Note: this repo's guard deny-lists `git -C` inside the app codebase, but the
> `/tmp/nirvana-pages` worktree is outside it — `git -C /tmp/nirvana-pages` is
> fine here. If your harness still blocks it, `cd /tmp/nirvana-pages` and run
> plain git.

## index.html

`index.html` on gh-pages is a flat list of published reports. Keep it minimal
and self-contained (same dark theme, amber accent). Adding a report = adding or
updating one `<li>`. Current shape:

```html
<!DOCTYPE html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nirvana reports</title>
<body style="background:#0d0f13;color:#e7e9ee;font-family:-apple-system,sans-serif;padding:24px">
<h1 style="color:#f59e0b">Nirvana reports</h1>
<ul>
  <li><a style="color:#f59e0b" href="<report>.html">YYYY-MM-DD · Title (kind)</a></li>
</ul>
</body>
```

If there are no reports yet, the `<ul>` shows a single placeholder line
("No reports yet.") — the empty state.

## Feedback loop

Delivery is one-way (publish → URL). Feedback is the user's plain-words reply
next session; for a **design** report that reply is the gate verdict. There is
no email step — `scripts/now_what.py send` is a disabled no-op that points here.
