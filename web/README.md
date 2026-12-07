# web/ — the deployed site

This folder is what Vercel serves, and `index.html` is the whole of it: the
ABC Bank explainer, which walks through one fraud case end to end for a
non-technical audience. It is a single self-contained file — no build step
runs at deploy time, so there is nothing here to break on a dependency change
the week before a demo.

Its case data is written by hand for the story. The "Results on 250 cases"
figures are the real benchmark numbers from [`../RESULTS.md`](../RESULTS.md).

Editing `index.html` and pushing to `main` redeploys the site.

## The dashboard is not deployed

The investigation dashboard in [`../frontend/`](../frontend) runs against the
real pipeline and is kept for local demos, not for the hosted site. To show
it, run the backend and the dev server as described in the root
[README](../README.md#quick-start).
