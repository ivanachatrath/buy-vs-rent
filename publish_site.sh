#!/bin/bash
# Publish the website to GitHub Pages (the gh-pages branch).
# Run this after changing the model or the page:  ./publish_site.sh
set -euo pipefail
cd "$(dirname "$0")"
REMOTE=$(git remote get-url origin)
SITE=$(mktemp -d)
mkdir -p "$SITE/rentvsbuy" "$SITE/scenarios"
cp web/index.html "$SITE/index.html"
cp rentvsbuy/__init__.py rentvsbuy/model.py rentvsbuy/compare.py rentvsbuy/report.py "$SITE/rentvsbuy/"
cp scenarios/example.json "$SITE/scenarios/"
cp -R data "$SITE/data"
touch "$SITE/.nojekyll"
cd "$SITE"
git init -q -b gh-pages
git add -A
git -c user.name="$(git -C "$OLDPWD" config user.name)" -c user.email="$(git -C "$OLDPWD" config user.email)" \
    commit -q -m "Publish site"
git push -q -f "$REMOTE" gh-pages
rm -rf "$SITE"
echo "Published. Live in a minute or two at https://ivanachatrath.github.io/buy-vs-rent/"
