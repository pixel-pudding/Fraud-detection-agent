# web/ — the deployed site

This folder is what Vercel serves. It is a plain static site: no build
step runs at deploy time, so there is nothing here to break on a
dependency change the week before a demo.

| Path         | What it is                                                    |
|--------------|---------------------------------------------------------------|
| `index.html` | The ABC Bank explainer — a walkthrough of one case for a non-technical audience. Its case data is written by hand for the story; the "Results on 250 cases" figures are the real benchmark numbers from `RESULTS.md`. |
| `dashboard/` | The real investigation dashboard, built from `frontend/`. Every number in it comes from a recorded run of the actual pipeline (`runs.json`), so it shows real claims, real verdicts and the real ledger. |

## Rebuilding the dashboard

`dashboard/` is committed, not built on Vercel. After changing
anything under `frontend/`, regenerate it:

```bash
npm --prefix frontend ci
npm --prefix frontend run build
rm -rf web/dashboard && mkdir -p web/dashboard
cp -r frontend/dist/. web/dashboard/
```

Then commit `web/dashboard/`. Pushing to `main` redeploys.

## Refreshing the recorded runs

`dashboard/runs.json` is captured from the live API. With the backend
running locally:

```bash
python scripts/capture_runs.py
```

That rewrites `frontend/public/runs.json`; rebuild as above to pick it up.

## A note on the two pages

The explainer is the story. The dashboard is the evidence. Show the
explainer to set up the problem, then open the dashboard to show that
the system behind the story is real.
