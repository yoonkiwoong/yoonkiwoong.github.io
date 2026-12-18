# yoonkiwoong.github.io

A minimal HTML-based blog repository containing all pages, styles, and written posts.

## Writing a post

Create a folder for the day under `content/posts/` and a numbered folder inside it, `1` for the first post of that day and `2` for the next. Put a single Markdown file in the numbered folder, with the slug on its first line:

```
content/posts/2026-12-18/1/Why I added RSS.md

<!-- slug: why-i-added-rss -->
```

The date and the slug become the URL (`/post/2026-12-18/why-i-added-rss/`) and the file name becomes the title. Write the slug in lowercase English words joined by hyphens, also when the title is in Korean. When the title changes, rename the file and change the slug, but leave the folder as it is: the build finds the old slugs in the git history and sends their URLs to the new one. Images placed in the same folder are copied next to the post. The published and updated dates shown on the page come from the folder's git history, not from its name.

Push to `main` and GitHub Actions builds the site and deploys it to GitHub Pages. The design comes from the [design](https://github.com/yoonkiwoong/design) submodule, so clone with `--recurse-submodules`. To build locally, `pip install markdown` and run `python build.py`; the output goes to `public/`.
