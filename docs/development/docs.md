# Documentation

The site is [docsify](https://docsify.js.org/): the Markdown under `docs/` is rendered client-side, so a page is the same
file you read on GitHub. The published site adds generated content.

## Layout

| Path | Content | Source |
|---|---|---|
| `docs/README.md`, `docs/howto/` | the landing page and how-to pages for managers and analysts | hand-written |
| `docs/guide/` | the user guide (narrative, astropy-style) | hand-written |
| `docs/api/` | the API reference, one page per module | **generated** by `tools/build_api_docs.py` from numpydoc docstrings (committed so GitHub renders it too) |
| `docs/development/` | these pages | hand-written; `img/feature-ranking.svg` is **generated** by `tools/make_feature_chart.py` (committed) |
| `docs/vendor/` | docsify 4.13.1 and Prism 1.29.0, MIT, copied from pdmbomgen's vendored set (no CDN, no fonts) | vendored |
| `_site/example/` | the compiled Carruthers reports, checks, WBS dictionary and pdmbomgen pages | **generated** by `scripts/build_site.sh` |
| `_site/CHANGES.md` | the changelog | copied |

## Publishing

`.github/workflows/pages.yml` builds `_site/` on every push to the branch it names (`main` on the published repository), runs
the tests first, and deploys the result to GitHub Pages through Actions (Settings → Pages → Source: *GitHub Actions*).
The site, with the compiled example, lives at the repository's Pages URL root. If the deploy job is refused because the
branch "is not allowed to deploy to github-pages", allow the mainline branch under Settings → Environments →
`github-pages` → Deployment branches and tags. When `docs/` is served without the build, the *generated* and *copied*
rows of the table above are missing and their links are dead. `docs/.nojekyll` and `_site/.nojekyll` stop GitHub's
Jekyll step from dropping `_sidebar.md`.

## Build and preview locally

```bash
bash scripts/build_site.sh _site
python3 -m http.server -d _site 8000     # open http://localhost:8000/
```

The script runs the tests' prerequisites (`finrep build`, `finrep report`, `finrep wbs-doc` on the example), runs pdmbomgen
on the example budget when it is installed, regenerates the API pages, and copies everything into `_site/`. `fact_cost.csv`
is never copied.

## Writing guidelines

- Two audiences, kept apart by section: pages under *For managers and analysts* use no code and no command lines; the user
  guide and API are for people who run Python.
- Follow the [astropy documentation guide](https://docs.astropy.org/en/latest/development/docguide.html): one narrative page per
  subpackage with examples, API pages from docstrings, a changelog, and the same terms everywhere (use the glossary in
  [Reading the report](../howto/reading-the-report.md)).
- The sidebar is `docs/_sidebar.md`; the search index paths are listed explicitly in `docs/index.html` (add new pages there).
- Links to compiled HTML pages carry docsify's `':ignore'` so they open as pages, not routes.
